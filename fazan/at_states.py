"""The laws of the nine Austrian states from RIS: `fazan law at-wien search|text|applicable`, and so for each code in `regions.AUSTRIA`.

RIS keeps them as it keeps federal law, and `at` reads both. Four things are different, and here is what they need:

- A state took its laws up between about 2000 and 2015, many with the words of that day under the first day of the law. The building
  act of Carinthia shows words of 2009 as "since 1996". The head of a law lists every change, so a change without a wording of its own tells.
- Some wordings are missing between two others. That is a day without words, and no repeal.
- Several states name at a wording the act that ended it, not the one that wrote it.
- Changes stand in the gazette of the state, which RIS has whole: in 2026 the count of its issues was the number of the newest one, in all nine.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from functools import cached_property
import re
from typing import Any, Iterable

from fazan import _law, applicable, at
from fazan._http import EXIT_NOT_FOUND, EXIT_USAGE, die, emit
from fazan.act import recognise
from fazan.regions import AUSTRIA

API = "https://data.bka.gv.at/ris/api/v2.6/Landesrecht"
UNDATED = "20120301"  # documents without a day of their own were in RIS by then: the first days given are of December 2010 to February 2012
LATE = 3  # years after which a change of a state counts as started
MAX_NAMED = 6
# (name in RIS, its name in the addresses, how a search names the state, the sign of its gazette)
_STATES = {
    "at-wien": ("Wien", "LrW", "Wien", "WI"),
    "at-noe": ("Niederösterreich", "LrNO", "Niederoesterreich", "NI"),
    "at-ooe": ("Oberösterreich", "LrOO", "Oberoesterreich", "OB"),
    "at-sbg": ("Salzburg", "LrSbg", "Salzburg", "SA"),
    "at-tirol": ("Tirol", "LrT", "Tirol", "TI"),
    "at-vbg": ("Vorarlberg", "LrVbg", "Vorarlberg", "VO"),
    "at-stmk": ("Steiermark", "LrStmk", "Steiermark", "ST"),
    "at-ktn": ("Kärnten", "LrK", "Kaernten", "KA"),
    "at-bgld": ("Burgenland", "LrBgld", "Burgenland", "BU"),
}
# The lists of changes write "LGBl. Nr. 25/2026", "LGBl Nr  31/2001" and "LGBL Nr 7/2002", and older gazettes had other names.
_ISSUE = re.compile(r"LGBl\.?\s*(?:für Wien\s*)?(?:Nr\.?\s*)?0*(\d+/\d{4})", re.I)
_LISTED = re.compile(r"\b(?:[LB]?GBl|VBl|VOBl)\.?\s*(?:(?:der Stadt|für) Wien\s*|Tirol\s*|I{1,3}\s+)?(?:Nr\.?\s*)?0*(\d+/\d{4})", re.I)
_OVERTURNED = re.compile(r"aufgehoben|aufhebt|Aufhebung|(?:verfassungs|gesetz)widrig|[Bb]erichtig|Druckfehler")

_CITED = re.compile(r"\b(?:in der Fassung|zuletzt geändert)\b[^;:]*?\d+/\d{4}(?:(?:, | und )(?:LGBl\.? ?)?(?:Nr\.? ?)?\d+/\d{4})*")


def book(code: str) -> at.Book:
    name, page, asked, _ = _STATES[code]
    return at.Book(code, name, API, "LrKons", "Landesrecht", page, "LgblAuth", "Lgblnummer", ((f"Bundesland_SucheIn{asked}", "true"),), ("LG", "LVG", "Gesetz", "Landesgesetz"))


def _year(number: str) -> int:
    """Of "LGBl. Nr. 11/1930". Lower Austria numbered its laws by subject until 2014, "LGBl. 5500-11": then 0."""
    found = re.search(r"/(\d{4})$", number)
    return int(found[1]) if found else 0


def _issue(number: str) -> str:
    return number.split()[-1].lstrip("0") if number else ""


@dataclass(frozen=True)
class Law(at.Law):
    every: tuple[at.Norm, ...] = ()  # all wordings of all its provisions, its heads too

    @cached_property
    def by_id(self) -> dict[str, at.Norm]:
        return {n.id: n for n in self.every}

    @cached_property
    def taken_up(self) -> str:
        """The day by which RIS had the law. A provision whose first wording begins later was not in it before."""
        return min((n.published or UNDATED for n in self.every), default=UNDATED)

    @cached_property
    def untraced(self) -> tuple[str, ...]:
        """The changes that the head lists and that left no wording: "31/2001"."""
        shown = {_issue(n.changed_by) for n in self.every if n.label != "§ 0"} | {_issue(h.stem) for h in self.heads}
        listed = {number for h in self.heads for number in _LISTED.findall(h.history)}
        return tuple(sorted(listed - shown, key=lambda number: (_year(number), int(number.partition("/")[0]))))

    @cached_property
    def unlisted(self) -> bool:
        """Whether the law was changed and its head lists no change."""
        return not any(h.history or h.changed_by != h.stem for h in self.heads) and any(n.changed_by != n.stem for n in self.every if not n.transitional)

    def about(self, **asked: str) -> list[at.Norm]:
        kind = asked.get("Abschnitt.Typ")
        if day := asked.get("Fassung.FassungVom", "").replace("-", ""):
            return [n for n in self.every if n.covers(day)]
        if not kind:
            return [self.by_id.get(n.id, n) for n in self.book.norms(self.number, **asked)]
        sign = {"Paragraph": "§", "Artikel": r"Art\.", "Anlage": r"Anl\."}[kind]
        return [n for n in self.every if re.search(rf"{sign} ?{asked['Abschnitt.Von']}(?!\d)", n.label)]

    def absence(self, norms: list[at.Norm], day: str) -> tuple[str, str, tuple[tuple[str, bool], ...]]:
        before, after = [n for n in norms if n.begins <= day], [n for n in norms if n.begins > day]
        if before:
            last = max(before, key=lambda n: n.ends)
            if last.repealed or not after:
                told = () if last.repealed else ((f"RIS ends the last wording of {last.label} on {at._day(last.ends)} and does not say that it was repealed. Look at {last.page}", False),)
                return "not_in_force", f"NOT IN FORCE on this date: the last wording ended on {last.ends}" + (f", the next starts on {after[0].begins}" if after else ""), told
            told = f"RIS has no wording of {last.label} from {at._day(last.ends)} to {at._day(after[0].begins)}, and does not say that it was repealed. Look in the gazette of the time: {last.page}"
            return "unknown", f"CHECK: RIS has no wording for this date, only until {last.ends} and from {after[0].begins}", ((told, True),)
        first = after[0]
        made = _year(first.stem)
        new = first.begins == self.starts and (made == int(first.begins[:4]) or made + 1 == int(first.begins[:4]) and not first.begins.endswith("0101"))
        if made > int(day[:4]) or self.taken_up <= day or new:
            return "not_yet_in_force", f"NOT YET IN FORCE on this date: starts {first.begins}", ()
        told = f"the first wording of {first.label} in RIS starts on {at._day(first.begins)}, and RIS does not hold every older one: on {at._day(day)} it can have been in force. Look in the gazette of the time: {self.page}"
        return "unknown", f"CHECK: RIS has no wording this old, its first one starts on {first.begins}", ((told, True),)

    def doubt(self, norm: at.Norm, day: str) -> str:
        taken = int((norm.published or UNDATED)[:4])
        begins, asked = int(norm.begins[:4]), int(day[:4])
        shown = f"RIS gives these words of {norm.label} for every day since {at._day(norm.begins)}, but it took them up later, "
        if self.unlisted and begins < taken and asked < taken:
            return shown + f"and does not list the changes of the law. On {at._day(day)} the words can have been others. Look in the gazette of the time: {self.page}"
        changes = [number for number in self.untraced if begins <= _year(number) <= taken and asked < _year(number) + LATE]
        if not changes:
            return ""
        named = ", ".join(changes[:MAX_NAMED]) + (f" and {len(changes) - MAX_NAMED} more" if len(changes) > MAX_NAMED else "")
        return shown + f"and it has no wordings for these changes of the law: LGBl. {named}. On {at._day(day)} the words can have been others. Look whether one of them changed {norm.label}"

    def filed(self, acts: set[str]) -> list[tuple[at.Place, bool]]:
        return [(named, False) for n in self.every if n.transitional and n.stem.split()[-1] in acts and (named := at.place(n.name))]

    def missing(self, day: str) -> list[str]:
        lacking = [w[0].name for w in self._by_block.values() if not any(n.covers(day) for n in w) and self.absence(w, day)[0] == "unknown"]
        later = [n.name for n in self.every if n.label != "§ 0" and n.covers(day) and self.doubt(n, day)]
        few = lambda names: ", ".join(names[:MAX_NAMED]) + (f" and {len(names) - MAX_NAMED} more" if len(names) > MAX_NAMED else "")  # noqa: E731
        out = [f"RIS has no wording for this date of {few(lacking)}, and they can have been in force: ask for one with --article to see why"] if lacking else []
        return out + ([f"RIS may show later words of {few(later)}: ask for one with --article to see why"] if later else [])

    @cached_property
    def _by_block(self) -> dict[str, list[at.Norm]]:
        out: dict[str, list[at.Norm]] = {}
        for n in self.every:
            if n.label != "§ 0":
                out.setdefault(n.block, []).append(n)
        return out

    def stems(self, norms: Iterable[at.Norm]) -> dict[str, re.Pattern[str]]:
        out = {}
        for stem in {h.stem for h in self.heads[-1:]} or {n.stem for n in norms if not n.transitional}:
            number = _issue(stem)
            if _year(number):
                out[number] = re.compile(rf"(?<![\d/])0*{re.escape(number)}(?!\d)")
            elif number:  # "LGBl. 5500-11" is cited as LGBl. 5500
                subject = number.rpartition("-")[0] or number
                out[f"LGBl. {subject}"] = re.compile(rf"LGBl\.? ?(?:Nr\.? ?)?{re.escape(subject)}(?![\d/])")
        return out

    def passes_over(self, number: str, kind: str, listed: str) -> bool:
        act = bool(self.heads) and self.heads[-1].kind in self.book.acts
        return _issue(number) in _ISSUE.findall(listed) or act and kind == "Verordnung"  # a regulation cannot change an act

    def undone(self, root: Any, named: re.Pattern[str]) -> list[list[at.Line]]:
        """A judgment that annuls a provision, or a correction: the gazette tells of them in its own words."""
        lines = (" ".join("".join(e.itertext()).split()) for e in root.iter("{*}absatz", "{*}ueberschrift", "{*}listelem"))
        # The history of a law tells of older changes too: "zuletzt geändert durch ..., in der Fassung der Druckfehlerberichtigung ...".
        return [[at.Line("", line)] for line in lines if (found := named.search(line)) and _OVERTURNED.search(line[: found.start()] + _CITED.sub("", line[found.end() :]))]

    def address(self, gazette: str) -> str:
        found = re.fullmatch(r"LGBl\.? ?(?:Nr\.? ?)?0*(\d+)/(\d{4})", gazette)
        return f"{at.SITE}eli/lgbl/{_STATES[self.book.code][3]}/{found[2]}/{found[1]}" if found else gazette


def _request(a: argparse.Namespace) -> Law:
    named = recognise(a.id)
    if named is None or named.source not in _STATES:
        r = next((x for x in AUSTRIA if x.code == getattr(a, "source", "")), None)
        if r is not None:
            die(
                f"{a.id!r} is not a law of {r.name}: write the code of the state and the Gesetzesnummer, such as {r.example}. "
                f"Find it with `fazan search --in {r.code} WORDS`",
                EXIT_USAGE,
                tool=at.TOOL,
            )
        die(f"{a.id!r} is not a law of an Austrian state: write the code of the state and the Gesetzesnummer, such as {AUSTRIA[0].example}. Find it with `fazan search --in {AUSTRIA[0].code} WORDS`", EXIT_USAGE, tool=at.TOOL)
    if a.source in _STATES and a.source != named.source:
        die(f"{named.id} is a law of {_STATES[named.source][0]}: use `fazan law {named.source}`", EXIT_USAGE, tool=at.TOOL)
    where, number = book(named.source), named.id.partition("/")[2]
    every = tuple(where.norms(number))
    if not every:
        die(f"RIS has no law of {where.name} with the number {number}. Find it with `fazan search --in {where.code} WORDS`", EXIT_NOT_FOUND, tool=at.TOOL)
    return Law(number, tuple(n for n in every if n.label == "§ 0"), where, every)


def cmd_search(a: argparse.Namespace) -> None:
    if a.source not in _STATES:
        _law.which("at-states", "Austrian state", AUSTRIA)
    rows = at.find_laws(a.query, book(a.source))
    if not rows:
        die(f"No law of {_STATES[a.source][0]} has {a.query!r} in its title", EXIT_NOT_FOUND, tool=at.TOOL)
    for r in rows[: a.limit]:
        emit(r)


def add_parser(top: Any) -> None:
    about = "Laws of the Austrian states from RIS, each provision as it stood on a day. Use the code of the state in place of at-states: " + ", ".join(f"{r.code} ({r.name})" for r in AUSTRIA)
    sub = top.add_parser("at-states", aliases=list(_STATES), help=about).add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by the words of its title or by its abbreviation")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day")
    p.add_argument("id", help="at-wien/20000006: the Gesetzesnummer with the code of the state in front, or the address of the act on ris.bka.gv.at")
    p.add_argument("--article", help='63, "Art. 7", "Art. 2, LGBl. Nr. 34/2013", "Anlage 1"')
    p.add_argument("--as-of", help="YYYY-MM-DD or YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=lambda a: at.save_text(a, _request(a)))
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the transitional rules RIS files under the law", lambda a, days: at.compared(a, days, _request(a)))
    p.add_argument("id")
    p.add_argument("--article")
