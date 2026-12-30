"""What CELLAR links to an EU act: the national acts that the states notified for a directive (`fazan law eu national`),
and the later decisions that cite a case (`fazan law eu cited-by`). A link is a lead and never evidence of the law itself, so nothing is saved."""
from __future__ import annotations

import argparse
from collections import Counter
import re
from typing import Any
from urllib.parse import quote

from fazan import eu
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, die, emit, info
from fazan._law import TOOL
from fazan.act import PT_ELI, corrected, recognise
from fazan.sources import _norm

MOST = 20000  # rows in one answer. CELLAR gave 12,000 in one answer on 30 December 2026
_CDM = "http://publications.europa.eu/ontology/cdm#"
_COUNTRY = "http://publications.europa.eu/resource/authority/country/"
# The code of a state in CELLAR, and its name. The place in `act.recognise` is the two-letter code.
STATES = {
    "AUT": ("at", "Austria"), "BEL": ("be", "Belgium"), "BGR": ("bg", "Bulgaria"), "HRV": ("hr", "Croatia"), "CYP": ("cy", "Cyprus"), "CZE": ("cz", "Czechia"),
    "DNK": ("dk", "Denmark"), "EST": ("ee", "Estonia"), "FIN": ("fi", "Finland"), "FRA": ("fr", "France"), "DEU": ("de", "Germany"), "GRC": ("el", "Greece"),
    "HUN": ("hu", "Hungary"), "IRL": ("ie", "Ireland"), "ITA": ("it", "Italy"), "LVA": ("lv", "Latvia"), "LTU": ("lt", "Lithuania"), "LUX": ("lu", "Luxembourg"),
    "MLT": ("mt", "Malta"), "NLD": ("nl", "Netherlands"), "POL": ("pl", "Poland"), "PRT": ("pt", "Portugal"), "ROU": ("ro", "Romania"), "SVK": ("sk", "Slovakia"),
    "SVN": ("si", "Slovenia"), "ESP": ("es", "Spain"), "SWE": ("se", "Sweden"), "GBR": ("uk", "United Kingdom"),
}
_OTHER_NAMES = {"gr": "GRC", "gb": "GBR", "czech republic": "CZE", "the netherlands": "NLD", "slovak republic": "SVK"}
NATIONAL_NOTE = (
    "This is what the states reported to the Commission. An act that is missing here does not prove that nothing was done. "
    "The list does not say from which day a national rule applies: take the wording on a date from the national source."
)


def _rows(query: str) -> list[dict[str, str]]:
    rows = eu._cellar_sparql(f"{eu._SPARQL_PREFIXES}{query} LIMIT {MOST}")[1]
    if len(rows) >= MOST:
        die(f"CELLAR has more than {MOST - 1} rows for this question, so the list would be cut off", EXIT_UPSTREAM, tool=TOOL)
    return rows


def _counted(query: str) -> int:
    rows = _rows(query)
    if len(rows) != 1 or not rows[0]["n"].isdigit():
        die("CELLAR gave no number of results: nothing shows that the list is complete", EXIT_UPSTREAM, tool=TOOL)
    return int(rows[0]["n"])


def _whole(found: int, counted: int, what: str) -> None:
    """CELLAR counts apart from its list: a list that was cut off must not look complete."""
    if found != counted:
        die(f"CELLAR counted {counted} {what} but listed {found}: the list is not complete. Ask again with --no-cache", EXIT_UPSTREAM, tool=TOOL)


def _shown(shown: int, total: int, what: str = "act") -> str:
    return f"{total} {what}{'' if total == 1 else 's'}" + (f" (only the first {shown} are shown: raise --limit)" if shown < total else "")


def _limit(value: int) -> int:
    if value < 1:
        die("--limit must be 1 or more", EXIT_USAGE, tool=TOOL)
    return value


# ---------------- national acts for a directive ----------------

def _directive(given: str) -> str:
    """The CELEX number of a directive or framework decision, by its CELEX number or as people cite it: 2019/771, 93/13/EEC."""
    text = given.strip()
    celex = corrected(re.sub(r"^0(\d{4}[A-Z]{1,2}\d{4})(?:-\d{8})?$", r"3\1", text.upper()))
    cited = re.fullmatch(r"(?:council )?(framework decision|directive)?\s*(?:\((?:EU|EC|EEC|Euratom)\)\s*)?(?:no\.?\s*)?(\d{4}|\d\d)/(\d{1,4})(?:/([a-z]+))?", text, re.I)
    if re.fullmatch(r"3\d{4}[A-Z]{1,2}\d{4}", celex):
        asked = [celex]
    elif cited:
        kind, year, number, body = cited.groups()
        year = year if len(year) == 4 else f"19{year}"
        frame = (kind or "").lower().startswith("framework") or (body or "").upper() == "JHA"
        # Before 2015 a directive, a decision and a regulation could share one number.
        asked = [f"3{year}{letter}{int(number):04d}" for letter in ("F" if frame else "L" if kind or body else "LFRD")]
    else:
        die(f"{given!r} is not the number of a directive: use 2019/771, 93/13/EEC or 32019L0771", EXIT_USAGE, tool=TOOL)
    known = {r["c"] for r in _rows(f"SELECT DISTINCT ?c WHERE {{ VALUES ?c {{ {' '.join(map(eu._celex_literal, asked))} }} ?w cdm:resource_legal_id_celex ?c }}")}
    found = next((c for c in asked if c in known), "")
    if not found:
        die(f"CELLAR knows no act {' or '.join(asked)}. Find the number with `fazan law eu search`", EXIT_NOT_FOUND, tool=TOOL)
    if found[5:-4] == "R":
        die(f"{found} is a regulation: it applies in every member state by itself, and states notify no acts for it. Only directives and framework decisions have such a list", EXIT_USAGE, tool=TOOL)
    if found[5:-4] not in ("L", "F"):
        die(f"{found} is not a directive or a framework decision: CELLAR has a list of national acts only for those", EXIT_USAGE, tool=TOOL)
    return found


def _state(given: str) -> str:
    asked = _norm(given)
    for code, (short, name) in STATES.items():
        if asked in (code.lower(), short, _norm(name)):
            return code
    if asked in _OTHER_NAMES:
        return _OTHER_NAMES[asked]
    die(f"--country {given!r} is not a state that notifies directives; use ESP, ES or Spain. Codes: {', '.join(STATES)}", EXIT_USAGE, tool=TOOL)


def _day(values: set[str]) -> str | None:
    """CELLAR writes 1001-01-01 for a day it does not know."""
    return min((v[:10] for v in values if v > "1700"), default=None)


def _as_cited(state: str, facts: dict[str, set[str]]) -> set[str]:
    """What a state gave as the number of its act, in a form that `recognise` knows. A bare 84/2021 is not enough: the order of
    number and year differs, and laws and decrees have numbers of their own."""
    numbers = facts["reference"] | facts["local"] | facts["gazette_number"]
    titles, kinds = facts["title"], {_norm(k) for k in facts["type"]}
    found = numbers | titles | {link.rstrip("#") for link in facts["link"] | facts["eli"]}

    def matches(pattern: str, among: set[str]) -> list[re.Match[str]]:
        return [m for text in among if (m := re.match(pattern, " ".join(text.split()), re.I))]

    if state in ("CZE", "SVK"):  # only when the title opens with the act itself: many go on with the act that they change
        found |= {m[1] for m in matches(r"(?:ústavní zákon|zákon|vyhláška|nařízení vlády|nariadenie vlády(?: SR| Slovenskej republiky)?) č\. ?(\d+/\d{4} (?:Sb|Zb|Z\. ?z)\.)", titles)}
    elif state == "FIN":
        found |= {f"fi/{m[2]}/{m[1]}" for m in matches(r"(\d+)/(\d{4})$", facts["local"]) if any(f"({m[0]})" in title for title in titles)}
    elif state == "IRL":
        found |= {f"ie/{m[2]}/act/{m[1]}" for m in matches(r"(?:number|no\.?) (\d+) of (\d{4})$", facts["local"]) if any(title.strip().endswith(f"Act {m[2]}") for title in titles)}
    elif state == "PRT" and len(kinds) == 1 and (kind := min(kinds).replace(" ", "-")) in PT_ELI:
        found |= {f"pt/{kind}/{m[0]}" for m in matches(r"\d+(?:-[A-Z])?/\d{4}$", facts["local"])}
    elif state == "GBR" and kinds == {"act of the uk parliament"}:
        found |= {f"ukpga/{m[1]}/{m[2]}" for m in matches(r"(\d{4}) ch?\.? ?(\d+)$", facts["local"])}
    elif state == "GBR" and kinds == {"statutory instrument si"}:
        found |= {f"uksi/{m[1]}/{m[2]}" for m in matches(r"(?:SI )?(\d{4})/ ?(\d+)$", facts["local"])}
    return found


def _command(state: str, facts: dict[str, set[str]]) -> str | None:
    """The command that reads the act, None unless everything the state wrote names the same one."""
    acts = {(act.source, act.id) for text in _as_cited(state, facts) if (act := recognise(text)) and act.jurisdiction == STATES[state][0]}
    if len(acts) != 1:
        return None
    source, number = min(acts)
    return f"fazan law {source} text {number} --as-of YYYY-MM-DD"


_FACTS = {
    "title": "work_title", "type": "measure_national_implementing_type_act", "local": "resource_legal_id_local", "celex": "resource_legal_id_celex",
    "reference": "measure_national_implementing_reference_member-state", "gazette": "measure_national_implementing_name_official_journal",
    "gazette_number": "measure_national_implementing_number_official_journal", "page": "measure_national_implementing_page_official_journal",
    "published": "measure_national_implementing_date_official_journal", "notified": "measure_national_implementing_date_notification",
    "link": "measure_national_implementing_national_website_link", "eli": "eli",
}


def _measure(celex: str, state: str, facts: dict[str, set[str]], files: set[str]) -> dict[str, Any]:
    own = sorted(c for c in facts["celex"] if c.startswith(f"7{celex[1:]}"))  # the others belong to other directives

    def said(key: str) -> str | None:
        return " / ".join(sorted(" ".join(v.split()) for v in facts[key])) or None

    record = {
        "country": state,
        "title": said("title"),
        "type": said("type"),
        "number": said("local") or said("reference"),
        "gazette": ", ".join(filter(None, map(said, ("gazette", "gazette_number", "page")))) or None,
        "published": _day(facts["published"]),
        "notified": _day(facts["notified"]),
        "celex": own[0] if own else None,
        "other_directives": len({c[1:].split(state)[0] for c in facts["celex"]} - {celex[1:]}) or None,
        "link": f"https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{quote(own[0])}" if own else None,
        "national_link": said("eli") or said("link"),
        "text": sorted(files) or None,
        "read": _command(state, facts),
    }
    return {k: v for k, v in record.items() if v is not None or k in ("title", "published")}


def cmd_eu_national(a: argparse.Namespace) -> None:
    limit, state = _limit(a.limit), _state(a.country) if a.country else ""
    celex = _directive(a.directive)
    link = f"?w cdm:resource_legal_id_celex {eu._celex_literal(celex)} . ?m cdm:measure_national_implementing_implements_resource_legal ?w"
    state_of = {r["m"]: r["a"].removeprefix(_COUNTRY) for r in _rows(f"SELECT DISTINCT ?m ?a WHERE {{ {link} . OPTIONAL {{ ?m cdm:measure_national_implementing_implemented_by_country ?a }} }}")}
    _whole(len(state_of), _counted(f"SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE {{ {link} }}"), "acts")
    counts = Counter(state_of.values())
    if unknown := counts.pop("", 0):
        info(f"WARNING: CELLAR names no state for {unknown} more acts", tool=TOOL)
    if not state:
        if not counts:
            die(f"CELLAR has no national act that a state notified for {celex}. {NATIONAL_NOTE}", EXIT_NOT_FOUND, tool=TOOL)
        for code, n in sorted(counts.items(), key=lambda c: STATES.get(c[0], ("", c[0]))[1]):
            emit({"country": code, "name": STATES.get(code, ("", code))[1], "acts": n})
        if none := [name for code, (_, name) in STATES.items() if code not in counts and code != "GBR"]:
            info(f"No act notified for {celex} by: {', '.join(none)}", tool=TOOL)
        info(f"{_shown(counts.total(), counts.total())} of {len(counts)} states for {celex}. {NATIONAL_NOTE} List them with --country", tool=TOOL)
        return
    name = STATES[state][1]
    if not counts[state]:
        die(f"CELLAR has no act that {name} notified for {celex}; {len(counts)} other states have some. {NATIONAL_NOTE}", EXIT_NOT_FOUND, tool=TOOL)
    acts = {m: {key: set() for key in _FACTS} for m, code in state_of.items() if code == state}
    names = {_CDM + prop: key for key, prop in _FACTS.items()}
    files: dict[str, set[str]] = {}
    addresses = sorted(acts)
    for i in range(0, len(addresses), 40):  # CELLAR cuts off queries of about 8,000 characters
        these = f"VALUES ?m {{ {' '.join(f'<{m}>' for m in addresses[i : i + 40])} }}"
        for r in _rows(f"SELECT DISTINCT ?m ?p ?o WHERE {{ {these} ?m ?p ?o . FILTER(?p IN ({', '.join(f'<{p}>' for p in names)})) }}"):
            if r["o"].strip():
                acts[r["m"]][names[r["p"]]].add(r["o"])
        for r in _rows(f'SELECT DISTINCT ?m ?u WHERE {{ {these} ?e cdm:expression_belongs_to_work ?m . ?u cdm:manifestation_manifests_expression ?e ; cdm:manifestation_type ?t . FILTER(STR(?t) != "print") }}'):
            files.setdefault(r["m"], set()).add(r["u"].replace("http://", "https://") + "/DOC_1")
    _whole(sum(any(facts.values()) for facts in acts.values()), len(acts), f"acts of {name}")
    records = [_measure(celex, state, facts, files.get(m, set())) for m, facts in acts.items()]
    records.sort(key=lambda r: (r["published"] or r.get("notified") or "", r["title"] or ""), reverse=True)
    shown = records[:limit]
    for record in shown:
        emit(record)
    info(f"{_shown(len(shown), len(records))} that {name} notified for {celex}, newest first. {NATIONAL_NOTE}", tool=TOOL)
    if any("read" in r for r in shown):
        info("`read` is the command for the act itself: put in the day of the case. A source may have no text of an act that only changes others", tool=TOOL)
    if any("text" in r for r in shown):
        info("`text` is the copy that the state sent, as it was then: it does not show later changes", tool=TOOL)


# ---------------- later decisions that cite a case ----------------

# The second letter of a court CELEX. N, A, B and G are notices in the Official Journal: a case brought, its result.
_KINDS = {
    "J": "judgment", "O": "order", "C": "opinion of the Advocate General", "P": "view of the Advocate General",
    "V": "opinion of the Court", "X": "ruling", "D": "decision", "S": "seizure order", "T": "third-party proceedings",
}
_DECISION = re.compile(r"6(\d{4})([CTF])([A-Z])(\d{4})(?:\(\d+\))?")
CITED_NOTE = "That a document cites the case does not say whether it follows the case or departs from it: read it. The list can be incomplete."


def _case(celex: str) -> str:
    """The number people cite: C-49/14, or 120/78 for a case from before the General Court existed (1989)."""
    year, court, _, number = _DECISION.fullmatch(celex).groups()
    return ("" if year < "1989" else f"{court}-") + f"{int(number)}/{year[2:]}"


def _judgment(given: str) -> tuple[str, str]:
    """(CELEX, day) of a decision given by its CELEX, its ECLI or its case number."""
    text = " ".join(given.split()).upper().replace("\u2011", "-").replace("\u2013", "-")
    if text.startswith("ECLI:"):
        text = eu._eu_celex_of_ecli(text)
    cited = re.fullmatch(r"(?:CASE )?(?:([CTF])-)?(\d{1,4})/(\d\d)(?: P(?:PU)?)?", text)
    if cited:
        court, number, year = cited.groups()
        stem = f"6{'19' if year > '51' else '20'}{year}{court or 'C'}"
        asked = [f"{stem}J{int(number):04d}", *(f"{stem}{kind}{int(number):04d}{part}" for kind in "OVX" for part in ("", *(f"({n:02d})" for n in range(1, 10))))]
    elif (found := _DECISION.fullmatch(text)) and found[3] in _KINDS:
        asked = [text]
    else:
        die(f"{given!r} is not a decision of the EU courts: use C-49/14, 62014CJ0049 or an ECLI:EU:... number", EXIT_USAGE, tool=TOOL)
    days: dict[str, set[str]] = {}
    for r in _rows(f"SELECT DISTINCT ?c ?d WHERE {{ VALUES ?c {{ {' '.join(map(eu._celex_literal, asked))} }} ?w cdm:resource_legal_id_celex ?c . OPTIONAL {{ ?w cdm:work_date_document ?d }} }}"):
        days.setdefault(r["c"], set()).add(r["d"])
    if not days:
        die(f"CELLAR knows no decision {given!r}. Joined cases stand under the first number only; find it with `fazan law eu search --sector 6`", EXIT_NOT_FOUND, tool=TOOL)
    if asked[0] not in days and len(days) > 1:
        die(f"{given!r} has no judgment but several other decisions: choose {', '.join(sorted(days))}", EXIT_USAGE, tool=TOOL)
    celex = asked[0] if asked[0] in days else min(days)
    return celex, _day(days[celex]) or ""


def cmd_eu_cited_by(a: argparse.Namespace) -> None:
    limit = _limit(a.limit)
    celex, day = _judgment(a.case)
    name = f"{celex} ({_case(celex)}{f', {day}' if day else ''})"
    link = f'?w cdm:resource_legal_id_celex {eu._celex_literal(celex)} . ?m cdm:work_cites_work ?w ; cdm:resource_legal_id_celex ?c . FILTER(STRSTARTS(STR(?c), "6"))'
    found: dict[str, dict[str, set[str]]] = {}
    for r in _rows(f"SELECT DISTINCT ?c ?d ?e WHERE {{ {link} OPTIONAL {{ ?m cdm:work_date_document ?d }} OPTIONAL {{ ?m cdm:case-law_ecli ?e }} }}"):
        facts = found.setdefault(r["c"], {"day": set(), "ecli": set()})
        facts["day"].add(r["d"])
        facts["ecli"].add(r["e"])
    _whole(len(found), _counted(f"SELECT (COUNT(DISTINCT ?c) AS ?n) WHERE {{ {link} }}"), "documents")
    later, earlier = [], 0
    for number, facts in found.items():
        kind = _DECISION.fullmatch(number)
        if number == celex or not kind or kind[3] in "NABG":  # a summary has a suffix: 62014CJ0049_SUM
            continue
        on = _day(facts["day"])
        if on and on < day:
            earlier += 1
            continue
        later.append({
            "date": on, "case": _case(number), "kind": _KINDS.get(kind[3], f"document of type {kind[2]}{kind[3]}"), "celex": number,
            "ecli": max(facts["ecli"]) or None, "read": f'fazan law eu text "{number}"' if "(" in number else f"fazan law eu text {number}",
        })
    if earlier:
        info(f"{earlier} older documents cite it too, such as an opinion in the same case: not listed", tool=TOOL)
    if not later:
        die(f"CELLAR names no later judgment, order or opinion of the EU courts that cites {name}. Its list can be incomplete: this does not prove that nobody did", EXIT_NOT_FOUND, tool=TOOL)
    later.sort(key=lambda r: (r["date"] or "", r["celex"]), reverse=True)
    for record in later[:limit]:
        emit(record)
    kinds = ", ".join(f"{kind}: {n}" for kind, n in Counter(r["kind"] for r in later).most_common())
    info(f"{_shown(min(limit, len(later)), len(later), 'later document')} of the EU courts that cite {name}, newest first ({kinds}). {CITED_NOTE}", tool=TOOL)


def add_parsers(commands: Any) -> None:
    p = commands.add_parser("national", help="National acts that the states notified for a directive")
    p.add_argument("directive", help="2019/771, 93/13/EEC or 32019L0771; also a framework decision, 2002/584/JHA")
    p.add_argument("--country", help="ESP, ES or Spain; without it: the number of acts of each state")
    p.add_argument("--limit", type=int, default=20, help="Acts of the country to show (default 20)")
    p.set_defaults(fn=cmd_eu_national)

    p = commands.add_parser("cited-by", help="Later judgments, orders and opinions of the EU courts that cite a case")
    p.add_argument("case", help="C-49/14, 62014CJ0049 or ECLI:EU:C:2016:98")
    p.add_argument("--limit", type=int, default=20, help="How many to show, newest first (default 20)")
    p.set_defaults(fn=cmd_eu_cited_by)
