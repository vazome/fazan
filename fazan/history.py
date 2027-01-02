"""Since when the words of a Spanish law are the law, until when, and which act changed them: `fazan quotes "the words" --law NUMBER`.

One request for each law, which brings all its wordings. Only words and dates are compared: whether the new words mean something else is
for the reader."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import re
from typing import NamedTuple

from fazan import audit, quotes
from fazan._http import EXIT_BLOCKED, EXIT_OK, EXIT_UPSTREAM
from fazan._law import _iso_date, _today8

SHOWN = 500  # characters of what the law says today
PLACES = 3  # more articles with the same words that are told
NOWHERE = "IN NO WORDING"


class Place(NamedTuple):
    """An article that has the words, or had them once."""

    law: audit.Law
    key: str
    spells: list[audit.Spell]

    @property
    def name(self) -> str:
        return _name(self.key)


def report(wanted: list[str], acts: list[str], folder: Path, run: audit.Run) -> tuple[list[str], int]:
    """(lines to print, exit code): for each quotation, in the order given, what became of its words in these laws."""
    today = _today8()
    laws = [audit._spain(act, folder, run) for act in acts]
    out = []
    for law in laws:
        if law.unread:
            out.append(f"{law.id} NOT READ: {law.unread.partition('ERROR: ')[2] or law.unread}"[:400])
        else:
            ended = law.out_of_force(today)
            out.append(f"{law.id}  {law.title[:160]}" + (f"  {audit.iso(ended)}" if ended else ""))
            out += [f"  {audit.iso(note)[:500]}" for note in law.notes if not ended]
    read = [law for law in laws if not law.unread]
    if not read:
        return out, EXIT_UPSTREAM
    out.append(f"Every wording of {'this law' if len(read) == 1 else 'these laws'} was compared, up to today, {_iso_date(today)}.")
    nowhere = 0
    for n, quote in enumerate(wanted, 1):
        said, more = told(quote, read, today, several=len(laws) > 1)
        nowhere += said.startswith(NOWHERE)
        flat = quotes.flat(quote)
        out += [f"{n} {said}: \"{flat[:80]}{'...' if len(flat) > 80 else ''}\"", *(f"    {line}" for line in more)]
    return out, EXIT_UPSTREAM if len(read) < len(laws) else EXIT_BLOCKED if nowhere else EXIT_OK


def told(quote: str, laws: list[audit.Law], today: str, *, several: bool = False) -> tuple[str, list[str]]:
    """(what became of these words, the article and what it says today)"""
    quote = quote[m.end() :] if (m := _NUMBER.match(quote)) and len(quote) - m.end() > 20 else quote  # words keep their sense when a paragraph before them goes: the new number is told
    places = [Place(law, key, spells) for law in laws for key, ws in law.articles.items() if not audit._NO_RULE.match(_name(key)) and (spells := _whole(law, audit._spells(ws, quote), today))]
    if not places:
        return _nowhere(quote, laws, today)

    def when(s: audit.Spell) -> tuple[bool, bool, str, str]:
        """Today's words go first, then those that ended last, then those that come."""
        begun = s.first.begins <= today
        return begun and (not s.until or s.ends > today), begun, s.ends, s.first.begins

    places.sort(key=lambda p: max(map(when, p.spells)), reverse=True)
    law, key, spells = place = places[0]
    best = max(spells, key=when)
    since = f"since {best.begins}" + (f" ({best.first.by})" if best.first.by else "")
    lives, begun, *_ = when(best)
    court = audit._judged(next(iter(reversed(audit._on(law.articles[key], today))), best.first), _paragraphs_of(quote, best.first)) if lives else []
    if not begun:
        said = f"NOT YET THE LAW, only {since.replace('since', 'from', 1)}"
    elif court:
        said = f"STILL IN THE TEXT {since}, BUT A COURT ANNULLED OR LIMITED A PART OF THIS ARTICLE: read the note"
    elif lives and law.notes:
        said = f"STILL IN THE TEXT {since}, and it is NOT CERTAIN that this law is in force: read what stands beside its name above"
    elif lives:
        said = f"STILL THE LAW, {since}" + (f", but only {best.until}" if best.until else "")
    else:
        said = f"NO LONGER THE LAW since {best.until.removeprefix('until ')}. They were from {since.removeprefix('since ')}"
    if rest := [s for s in spells if s is not best]:
        said += f"; {'before that' if all(s.first.begins < best.first.begins for s in rest) else 'another time'} {audit._told_spells(rest)}"
    more = [(f"{law.id}, " if several else "") + place.name, *(f"The BOE's note: \"{note[:600]}\"" for note in court)]
    for w in (best.first, best.then):
        if w and (doubt := w.doubt(w.begins) or w.earlier and f"a part of this wording had effect already from {_iso_date(w.earlier)}"):
            more.append(f"CHECK the day, in the wording of {_iso_date(w.begins)}: {doubt}")
    if lives:
        more += _around(quote, law.articles[key], best.first, today)
    elif begun and not law.out_of_force(today):
        more += _now(quote, place, today)
    if also := [f"{p.law.id + ', ' if several else ''}{p.name} ({audit._told_spells(p.spells)})" for p in places[1:]]:
        more.append(f"The same words in: {'; '.join(also[:PLACES])}" + (f"; and {len(also) - PLACES} more" if len(also) > PLACES else ""))
    return said, more


def _now(quote: str, place: Place, today: str) -> list[str]:
    """What stands today in the place of words that are gone: in their article, or in another one where it is nearly the same."""
    live = {key: [w for w in audit._on(ws, today) if not w.over(today)] for key, ws in place.law.articles.items() if not audit._NO_RULE.match(_name(key))}
    here = live[place.key]
    near = audit._nearest(quote, [(place.key, w) for w in here])
    if near is None or near[0] < audit.SURELY_NEAR:
        away = audit._nearest(quote, ((key, w) for key, ws in live.items() for w in ws))
        near = away if away and away[0] >= audit.SURELY_NEAR else near
    if near:
        where = "" if near[1] == place.key else f", in {_name(near[1])}"
        return [f"The nearest words today{where}, {near[2].since()}: \"{near[4][:SHOWN]}\"", *(f"  {c}" for c in near[3][:4])]
    return [f"The article today, {here[-1].since()}: \"{audit._beside(quote, here[-1].lines, SHOWN)}\"" if here else "The article is no longer there"]


def _around(quote: str, wordings: list[audit.Wording], first: audit.Wording, today: str) -> list[str]:
    """What was changed since in the paragraph of words that still stand: a sentence that was added behind them can turn what they say."""
    def words(w: audit.Wording) -> tuple[str, str]:
        line = next((line for line in w.lines if audit._holds(line, quote)), "")
        return line, " ".join(audit._words(line))

    since = [w for w in wordings[next(n for n, w in enumerate(wordings) if w is first) :] if w.begins <= today and audit._holds(w.text, quote)]
    changed = next((w for before, w in reversed(list(zip(since, since[1:]))) if words(before)[1] != words(w)[1]), None)
    if not changed:
        return []
    old, line = words(since[0])[0], words(since[-1])[0]
    (was, rest), (now, other) = (((m[0].strip() if (m := _NUMBER.match(text)) else ""), " ".join(audit._words(text[m.end() :] if m else text))) for text in (old, line))
    if rest == other:
        return [f"Only the number before them is another one: {was or 'none'} then, {now or 'none'} today, {changed.since()}"]
    return [f"The same words, but the paragraph has other words around them, {changed.since()}. Today: \"{line if len(line) <= 2 * SHOWN else audit._beside(quote, [line], 2 * SHOWN)}\""]


_NUMBER = re.compile(r"\s*(?:\d{1,3}(?:\.?[ºª°])?[.)]?-?|[a-zñ]{1,2}\)|[IVX]{1,5}[.)])\s+(?=\S)")


def _name(key: str) -> str:
    return key.partition("\t")[2] or key


def _paragraphs_of(quote: str, w: audit.Wording) -> set[str]:
    return {n for n, lines in audit._paragraphs(w.lines).items() if audit._holds("\n".join(lines), quote)}


def _whole(law: audit.Law, spells: list[audit.Spell], today: str) -> list[audit.Spell]:
    """The same times within those of the act as a whole: the BOE does not close the articles of an act that ends."""
    begins = law.dates.get("fecha_vigencia") or ""
    if begins > today:
        return [s._replace(begins=_iso_date(begins), first=replace(s.first, begins=begins)) if s.first.begins < begins else s for s in spells]
    last = min((day for name in ("fecha_derogacion", "fecha_anulacion") if (day := law.dates.get(name))), default="")
    if last:
        return [s._replace(until=f"until {_iso_date(last)}, when the whole law ended", ends=last, then=None) if not s.until or s.ends > last else s for s in spells if s.first.begins < last]
    if law.out_of_force(today):
        return [s if s.until and s.ends <= today else s._replace(until="until the whole law ended, on a day that the BOE does not give", ends=today, then=None) for s in spells]
    return spells


def _nowhere(quote: str, laws: list[audit.Law], today: str) -> tuple[str, list[str]]:
    for law in laws:
        if any(audit._holds(w.text, quote) for key, ws in law.articles.items() if audit._NO_RULE.match(_name(key)) for w in ws):
            return "IN THE PREAMBLE OR A HEADING, which is no rule", []
    every = [((law, key), w) for law in laws for key, ws in law.articles.items() if not audit._NO_RULE.match(_name(key)) for w in ws]
    live = [(at, w) for at, w in every if w in audit._on(at[0].articles[at[1]], today) and not w.over(today)]
    of = f"{NOWHERE} of {' or '.join(law.id for law in laws)}"
    near = audit._nearest(quote, live) or audit._nearest(quote, every)
    if not near:
        return f"{of}, and nothing there is near them", []
    _, (law, key), w, changes, passage = near
    return of, [f"nearest: {law.id}, {_name(key)}, {w.since()}", *(f"  {c}" for c in changes[:6]), f"  there: \"{passage[:SHOWN]}\""]
