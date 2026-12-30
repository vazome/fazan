"""Decisions of the French ordinary courts (Cour de cassation, cours d'appel, tribunaux judiciaires and others), from JUDILIBRE, the open data of
the Cour de cassation: `fazan law fr-judicial search|text`.

It needs the pair of keys that `fr` uses, and an application that is subscribed to JUDILIBRE. What was found on 30 December 2026:

  - A search that finds no decision with all the words answers with decisions that have some of them, and says so in `relaxed` only.
  - `exact` is not exact: "congé avec offre de vente" also gives decisions with some of these words apart.
  - The number of a case can stand in a decision that has another number, so each result is compared with the number asked for. The search does
    not find every number of a commercial court.
  - Each court counts for itself: "21/02954" is the number of 14 decisions.
  - `zones` say where the pleas, the reasons and the ruling stand. Older decisions have none.
  - Now and then the service answers HTTP 400 to a question that it answers a minute later.
  - Some days of decision are wrong (a decision of an appeal court of the year 201).

The court replaces the names of the parties by letters in brackets. The text is saved as it came: the terms forbid to change it, to undo the
letters, and to compare or rate judges.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import re
from textwrap import shorten
from typing import Any
import unicodedata

from fazan import _law
from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, parse_json, safe_filename
from fazan.fr import KEYS, PACE, _token, keys

TOOL = "law"
API = "https://api.piste.gouv.fr/cassation/judilibre/v1.0"
PAGE = "https://www.courdecassation.fr/decision/"  # for people
CREDIT = "Base de données Open Data de la Cour de cassation (JUDILIBRE), Licence Ouverte 2.0"
SUBSCRIBE = "At https://piste.gouv.fr accept the terms of JUDILIBRE under API > Consentement CGU API, then tick JUDILIBRE in your PRODUCTION application. It can take some minutes"
KINDS = {"cc": "Cour de cassation", "ca": "cours d'appel", "tj": "tribunaux judiciaires", "tcom": "tribunaux de commerce", "cph": "conseils de prud'hommes"}
_KIND_NAMES = {"cour de cassation": "cc", "cour d appel": "ca", "tribunal judiciaire": "tj", "tribunal de commerce": "tcom", "conseil de prud hommes": "cph"}
ID = r"[0-9a-f]{24}"
ADDRESS = rf"(?:www\.)?courdecassation\.fr/decision/({ID})\b"
ECLI = r"ECLI:FR:CCASS:\d{4}:[A-Z0-9]+"
APPEAL = r"\d{2}-\d{2}\.\d{3}"  # of the Cour de cassation: 19-23.456. This form belongs to no other court
MOST = 50  # the most of one page
SCOPE = (
    "JUDILIBRE does not have every decision, and does not say what is missing. The courts below join step by step: on 30 December 2026 the oldest decisions found "
    "of the commercial courts were of January 2025, and those of the conseils de prud'hommes of October 2026"
)
# The parts that the Cour de cassation marks in the text. `doubts.of_speaker` reads these headings.
PARTS = {
    "introduction": "Heading of the decision", "expose": "Facts and procedure", "moyens": "Pleas of the parties", "motivations": "Reasons of the court",
    "dispositif": "Ruling", "annexes": "Annexed pleas",
}
ADDED = " (heading added by Fazan)"
UNMARKED = "Part that the source does not name"
WHOLE = "Text whose parts the source does not mark"


@dataclass(frozen=True)
class Decision:
    """A decision as JUDILIBRE records it."""

    id: str
    court: str
    numbers: tuple[str, ...]
    day: str  # YYYY-MM-DD, "" when it cannot be right
    ecli: str
    kind: str
    formation: str
    solution: str
    published: str
    summary: str

    @property
    def title(self) -> str:
        return ", ".join(filter(None, (self.court, f"n° {' and '.join(self.numbers)}" if self.numbers else "", self.day)))


def _said(value: Any) -> str:
    return " ".join(str(value or "").split())


def _decision(r: dict[str, Any]) -> Decision:
    """Raises when the record has not the form known."""
    kind, where = _said(r["jurisdiction"]), _said(r.get("location"))
    court = where if re.search(r"[^\W\d_]{3}.* ", where) else f"{kind} ({where})" if where else kind
    day = _said(r.get("decision_date"))[:10]
    if not re.fullmatch(ID, r["id"]) or not kind:
        raise ValueError("a record without an identifier or a court")
    return Decision(
        id=r["id"], court=", ".join(filter(None, (court, _said(r.get("chamber"))))), numbers=tuple(dict.fromkeys(_said(n) for n in (r.get("numbers") or [r.get("number")]) if n)),
        day=day if re.fullmatch(r"(?:1[89]|20)\d\d-\d\d-\d\d", day) and day.replace("-", "") <= _law._today8() else "",
        ecli=_said(r.get("ecli")), kind=_said(r.get("type")), formation=_said(r.get("formation")), solution=_said(r.get("solution_alt") or r.get("solution")),
        published="; ".join(map(_said, r.get("publication") or [])), summary=_said(r.get("summary")),
    )


def _get(path: str, **asked: Any) -> tuple[dict[str, Any], bytes, dict[str, str], str]:
    keys()
    status, body, headers, url = cached_get(
        API + path, params=asked, headers={"Accept": "application/json"}, token=_token, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=PACE, tool=TOOL,
    )
    if status in (401, 403):
        die(f"PISTE let the login with {' and '.join(KEYS)} pass and refused the question to JUDILIBRE (HTTP {status}). {SUBSCRIBE}", EXIT_CREDS, tool=TOOL)
    if status == 404 and path == "/decision":
        return {}, body, headers, url
    if status != 200:
        die(f"JUDILIBRE answered HTTP {status}, which says nothing about the decision; try again later: {url}", EXIT_UPSTREAM, tool=TOOL)
    said = parse_json(body, "JUDILIBRE", tool=TOOL)
    if not isinstance(said, dict):
        _misread(url)
    return said, body, headers, url


def _misread(url: str) -> None:
    die(f"JUDILIBRE answered in a form this command does not know, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)


def _search(**asked: Any) -> tuple[list[Decision], int, bool]:
    """(the decisions of one page, how many there are, whether the service left out words to find any)."""
    said, _, _, url = _get("/search", resolve_references="true", **asked)
    try:
        found, total = [_decision(r) for r in said["results"]], said["total"]
        if type(total) is not int or total < len(found):
            raise ValueError("the count does not fit the list")
        return found, total, bool(said["relaxed"])
    except (KeyError, TypeError, ValueError, AttributeError):
        _misread(url)
    raise AssertionError("unreachable")


# ---------------- search ----------------


def _plain(name: str) -> str:
    bare = "".join(c for c in unicodedata.normalize("NFKD", name.casefold()) if not unicodedata.combining(c))
    return re.sub(r"\W+", " ", bare).strip()


def _place(name: str) -> str:
    """"ca lyon" for "Cour d'appel de Lyon", "CA Lyon" and "cour d'appel Lyon"."""
    said = _plain(name)
    for long, short in _KIND_NAMES.items():
        said = re.sub(rf"^{long}\b", short, said)
    return re.sub(r"^(\w+) (?:de la|de l|du|des|de|d|la|le) (?=\w)", r"\1 ", said)


def _courts(asked: str | None) -> dict[str, Any]:
    """What to ask for: a kind of court, all of them, or one court."""
    said = _place(asked or "cc")
    if said == "all":
        return {"jurisdiction": list(KINDS)}
    if said in KINDS:
        return {"jurisdiction": said}
    kind = said.partition(" ")[0]
    if kind not in KINDS or kind == "cc":
        die(f"{asked!r} is no court of JUDILIBRE: write cc (Cour de cassation), ca, tj, tcom, cph, all, or one court such as \"CA Lyon\" or \"TJ Paris\"", EXIT_USAGE, tool=TOOL)
    listed, _, _, url = _get("/taxonomy", id="location", context_value=kind)
    places = listed.get("result")
    if not isinstance(places, dict) or not places:
        _misread(url)
    codes = [code for code, name in places.items() if _place(str(name)) == said] or [code for code, name in places.items() if said.partition(" ")[2] in _place(str(name)).partition(" ")[2]]
    if len(codes) != 1:
        named = "; ".join(str(places[c]) for c in codes[:12]) or "; ".join(map(str, places.values()))
        die(f"{'several courts have' if codes else 'no court has'} the name {asked!r}: {shorten(named, 3000)}", EXIT_USAGE, tool=TOOL)
    return {"jurisdiction": kind, "location": codes[0]}


def _show(d: Decision) -> None:
    emit({
        "id": d.id, "title": d.title, "court": d.court, "decision_date": d.day or None, **({"type": d.kind} if d.kind else {}), "file_numbers": "; ".join(d.numbers), **({"ecli": d.ecli} if d.ecli else {}),
        **({"outcome": d.solution} if d.solution else {}), **({"published": d.published} if d.published else {}), **({"note_by_editors": shorten(d.summary, 300, placeholder=" ...")} if d.summary else {}),
        "citation_url": PAGE + d.id, "fetch": f"fazan law fr-judicial text {d.id}",
    })


def cmd_search(a: argparse.Namespace) -> None:
    frm, to = (_law._check_date8(d, flag) for d, flag in ((a.frm, "--from"), (a.to, "--to")))
    words = " ".join(a.query.split())
    if a.limit < 1 or a.limit > MOST:
        die(f"--limit goes from 1 to {MOST}: read single decisions, never the whole list", EXIT_USAGE, tool=TOOL)
    if frm and to and frm > to:
        die("--from is later than --to", EXIT_USAGE, tool=TOOL)
    if not re.search(r"\w", words):
        die("give words of the decision", EXIT_USAGE, tool=TOOL)
    phrase = re.fullmatch(r'"([^"]+)"', words)
    if not phrase and '"' in words:
        die("this search takes one phrase alone, or words: put the whole query in quotation marks, or none of it", EXIT_USAGE, tool=TOOL)
    first, last = _law._iso_date(frm or "18000101"), _law._iso_date(to or _law._today8())
    asked = {
        "query": phrase[1] if phrase else words, "operator": "exact" if phrase else "and", "page_size": a.limit, "sort": "date" if a.newest else "scorepub", **_courts(a.court),
        **({"date_start": first, "date_end": last} if frm or to else {}), **({"field": "motivations"} if a.reasons else {}),
    }
    found, total, relaxed = _search(**asked)
    if (frm or to) and any(d.day and not first <= d.day <= last for d in found):
        die("JUDILIBRE gave decisions of other days than those asked for, so its answer cannot be used", EXIT_UPSTREAM, tool=TOOL)
    if relaxed or not found:
        die(f"no decision has all these words{' in its reasons (older decisions have no marked reasons)' if a.reasons else ''}. This does not show that there is none: ask with fewer words. {SCOPE}", EXIT_NOT_FOUND, tool=TOOL)
    courts = a.court or "the Cour de cassation (others with --court)"
    info(
        f"{total} found in {courts}, {min(len(found), a.limit)} shown, {'the newest' if a.newest else 'the best and the published ones'} first. "
        + ("The search is looser than the phrase: some results have its words apart. " if phrase else "The words can stand in any place and in another form. ")
        + ("" if a.reasons else "They can be those of a party: --reasons looks in the reasons of the court only. ") + SCOPE, tool=TOOL,
    )
    for d in found[: a.limit]:
        _show(d)


# ---------------- one decision ----------------


def _key(number: str) -> str:
    """One number of a case, however it is written: "19-23.456", "19-23456" and "P 19-23.456"; "RG 21/02954" and "21/2954"."""
    said = re.sub(r"^(?:POURVOI|RG|ROLE|N(?:[°º]S?|OS?\b)\.?|[\s:])+", "", _said(number).upper().replace("Ô", "O"))
    if m := re.fullmatch(r"(?:[A-Z] ?)?(\d\d)-?(\d\d)[. ]?(\d{3})", said):
        return f"{m[1]}-{m[2]}{m[3]}"
    if m := re.fullmatch(r"(\d\d)/(\d{1,5})", said):
        return f"{m[1]}/{int(m[2])}"
    return re.sub(r"\s", "", said)


def _by_number(asked: str, court: str | None) -> list[Decision]:
    """Every decision with this number or ECLI. Ends the run when there is none."""
    ecli = re.fullmatch(ECLI, asked, re.I)
    key = asked.upper() if ecli else _key(asked)
    if m := re.fullmatch(r"(\d\d)-(\d\d)(\d{3})", key):
        words = f"{m[1]}-{m[2]}.{m[3]}"
    elif m := re.fullmatch(r"(\d\d)/(\d+)", key):
        words = f"{m[1]}/{int(m[2]):05d}"
    else:
        words = key
    where = _courts(court or ("cc" if ecli or re.fullmatch(r"\d\d-\d{5}", key) else "all"))
    right: dict[str, Decision] = {}
    for page in range(4):
        found, total, relaxed = _search(query=words, operator="exact", page_size=MOST, page=page, **where)
        right |= {d.id: d for d in found if (d.ecli.upper() == key if ecli else key in map(_key, d.numbers))}
        if relaxed or (page + 1) * MOST >= total or not found:
            break
    else:
        info(f"WARNING: {total} decisions name {asked}, and only the first {4 * MOST} were looked at: name the court with --court", tool=TOOL)
    if not right:
        die(f"JUDILIBRE found no decision with the number {asked}{f' of {court}' if court else ''}. This does not show that there is none: its search misses some numbers, so try words of the decision too. {SCOPE}", EXIT_NOT_FOUND, tool=TOOL)
    return list(right.values())


def _resolve(asked: str, court: str | None) -> str:
    """The identifier of the one decision asked for."""
    said = _said(asked)
    if m := re.search(ADDRESS, said, re.I) or re.fullmatch(rf"({ID})", said, re.I):
        return m[1].lower()
    if not re.fullmatch(ECLI, said, re.I) and not re.fullmatch(r"\d\d-\d{5}|\d\d/\d{1,5}|\d{4}[A-Z/-]\d{3,10}", _key(said)) or said.upper().startswith("ECLI") and not re.fullmatch(ECLI, said, re.I):
        die(f"{asked!r} is not a number of a French ordinary court: write \"19-23.456\" (Cour de cassation), \"21/01234\" with --court \"CA Lyon\", an ECLI:FR:CCASS:..., or an id from the search", EXIT_USAGE, tool=TOOL)
    found = _by_number(said, court)
    if len(found) == 1:
        return found[0].id
    for d in sorted(found, key=lambda d: (d.day, d.id)):
        _show(d)
    die(f"{len(found)} decisions have the number {asked}: each court counts for itself, and one case can have several decisions. Choose by court and day, and ask with the id", EXIT_USAGE, tool=TOOL)
    raise AssertionError("unreachable")


def _parts(text: str, zones: Any) -> list[tuple[str, str]]:
    """The text cut where the court marks its parts, in its order and with every word."""
    cuts = sorted((int(s["start"]), int(s["end"]), PARTS.get(name, UNMARKED)) for name, segments in (zones or {}).items() for s in segments or [])
    if not cuts:
        return [(WHOLE, text)]
    out, at = [], 0
    for start, end, name in cuts:
        end = min(end, len(text)) if end <= len(text) + 1 else end  # the last part often ends one sign behind the text
        if not at <= start <= end <= len(text):
            raise ValueError("parts that overlap or leave the text")
        out += [(UNMARKED, text[at:start]), (name, text[start:end])]
        at = end
    return [(name, words) for name, words in [*out, (UNMARKED, text[at:])] if words.strip()]


def _lines(text: str) -> str:
    return "\n\n".join(" ".join(line.split()) for line in text.split("\n") if line.strip())


def _later(r: dict[str, Any]) -> list[str]:
    """Later decisions on the same case that the record names."""
    rows = [x for x in [r.get("forward"), *(r.get("timeline") or [])] if isinstance(x, dict)]
    day = _said(r.get("decision_date"))[:10]
    return list(dict.fromkeys(", ".join(filter(None, (_said(x.get("title")), _said(x.get("date")), _said(x.get("solution")), f"n° {_said(x.get('number'))}" if x.get("number") else ""))) for x in rows if _said(x.get("date")) > day))


def cmd_text(a: argparse.Namespace) -> None:
    wanted = _resolve(a.id, a.court)
    r, body, headers, url = _get("/decision", id=wanted, resolve_references="true")
    if not r:
        die(f"JUDILIBRE has no decision {wanted}. It can have been taken out: look at {PAGE}{wanted}", EXIT_NOT_FOUND, tool=TOOL)
    try:
        d, text = _decision(r), r["text"]
        if d.id != wanted or not isinstance(text, str):
            raise ValueError("another decision, or no text")
        parts, later = _parts(text, r.get("zones")), _later(r)
    except (KeyError, TypeError, ValueError, AttributeError):
        _misread(url)
        return
    if not text.strip():
        die(f"JUDILIBRE has only the record of this decision, and no words of it: {PAGE}{d.id}", EXIT_UPSTREAM, tool=TOOL)
    told = []
    if not d.day:
        told.append(f"the source gives no day of decision that can be right (it says {_said(r.get('decision_date')) or 'nothing'}): read it in the decision before you cite it")
    if r.get("partial"):
        told.append("the source has only a part of this decision: say so, and look at the whole one")
    if later:
        told.append(f"the record names later decisions on this case: {'; '.join(later)}. Read them before you rely on this one")
    if parts[0][0] == WHOLE:
        told.append("the source does not mark whose words stand where. Older decisions of the Cour de cassation repeat the plea before they answer it, and print the pleas of the parties below the ruling: look whose words you quote")
    for line in told:
        info(f"WARNING: {line}", tool=TOOL)
    if not later:
        info("the record names no later decision on this case, which does not show that there was none", tool=TOOL)
    if d.published or d.summary:
        info("the summary and the key words are the work of the editors of the court, and are not saved as its words", tool=TOOL)
    changed = _said(r.get("update_date"))
    _law.save_document(
        a.out, safe_filename(f"FR_{d.numbers[0] if d.numbers else 'decision'}_{d.id}"), ".json", body,
        "\n\n".join(f"## {name}{ADDED}\n\n{_lines(words)}" for name, words in parts),
        kind="judgment", title=d.title,
        fields={
            "id": d.id, "jurisdiction": "fr", "official": True, "court": d.court, "title": d.title, "type": d.kind, "formation": d.formation, "file_numbers": "; ".join(d.numbers), "ecli": d.ecli or None, "outcome": d.solution, "identity": "confirmed",
            "version_or_as_of": d.day or None, "decision_date": d.day or None, "published": d.published, "later_decisions": later, "warnings": told, "last_change_on_site": changed,
            "credit": f"{CREDIT}. Last update of the decision: {changed or 'not said'}. Read on {headers[RETRIEVED_AT][:10]}",
            "terms": "The words are those of the source, unchanged, and the letters in brackets stand for names that the court took out: do not try to find out who it is. Name the court, its formation and the day with each quotation. French law forbids to use these data to rate, compare or predict single judges",
        },
        source_url=url, retrieved_at=headers[RETRIEVED_AT], citation_url=PAGE + d.id, min_text=0,
    )


def add_parser(top: Any) -> None:
    fr = top.add_parser("fr-judicial", help=f"Decisions of the French ordinary courts: Cour de cassation, appeal courts, tribunals (JUDILIBRE; needs a free pair of keys, {' and '.join(KEYS)})").add_subparsers(dest="cmd", required=True)
    p = fr.add_parser("search", help="Search the decisions by words, court and day", description=f"Searches the whole text. Without --court, only the Cour de cassation. {SCOPE}.")
    p.add_argument("query", help='French words that must all be there, or one phrase in quotation marks: \'"dépôt de garantie"\'')
    p.add_argument("--court", help='cc (default), ca, tj, tcom, cph, all, or one court: "CA Lyon", "TJ Paris"')
    p.add_argument("--reasons", action="store_true", help="only where the words stand in the reasons of the court (leaves out older decisions, which have no marked reasons)")
    p.add_argument("--from", dest="frm", help="Decided on or after YYYYMMDD")
    p.add_argument("--to", help="Decided on or before YYYYMMDD")
    p.add_argument("--newest", action="store_true", help="the newest first, and not the best")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(fn=cmd_search)
    p = fr.add_parser("text", help="Save one decision (the official record and its text)")
    p.add_argument("id", help='number (19-23.456, 21/01234), ECLI:FR:CCASS:..., id from the search, or address on courdecassation.fr; several decisions with one number are listed')
    p.add_argument("--court", help='for a number that many courts use: "CA Lyon"')
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
