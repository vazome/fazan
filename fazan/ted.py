"""Notices of public contracts in TED, the supplement of the Official Journal of the EU: find them, and save one with the later notices on it.

Registered as `fazan law ted ...` by fazan/law.py. Read from the search API, which needs no key. The website asks programs for a human
check, so the full page and the XML of a notice are only named, for a person to open. The API gives the fields of a notice since eForms
(2022 to 2023) with their texts, and only a few of an older one. It holds names, mail addresses and phone numbers of persons in fields of
their own: these are never asked for.
"""
from __future__ import annotations

import argparse
import json
import re
from typing import Any, Iterable

from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info, write_artifact
from fazan._law import FRESH_S, _check_date8
from fazan.es_sources import _row
from fazan.lei import UNSTATED, page
from fazan.stored import local_day
from fazan.us_data import _flat, _Number

TOOL = "law"
API = "https://api.ted.europa.eu/v3/notices/search"
SITE = "https://ted.europa.eu/"
MAX_ROWS = 50
MAX_RELATED = 100
MAX_VALUES = 60  # of one field: a notice on many lots repeats some of them hundreds of times
NATIONAL = "TED holds what buyers had to publish in the whole EU. Most tenders below the EU thresholds are only in national portals, so \"not found\" does not show that there was no tender."
COUNTRIES = dict(
    pair.split(":") for pair in "AT:AUT BE:BEL BG:BGR HR:HRV CY:CYP CZ:CZE DK:DNK EE:EST FI:FIN FR:FRA DE:DEU GR:GRC EL:GRC HU:HUN IE:IRL IT:ITA LV:LVA LT:LTU LU:LUX MT:MLT NL:NLD PL:POL PT:PRT RO:ROU SK:SVK SI:SVN "
    "ES:ESP SE:SWE IS:ISL LI:LIE NO:NOR CH:CHE GB:GBR UK:GBR MK:MKD ME:MNE RS:SRB AL:ALB BA:BIH TR:TUR UA:UKR MD:MDA GE:GEO".split()
)
KINDS = {  # the word of the command: (what it asks TED for, what it is)
    "planning": ("form-type=planning", "announced for later"), "call": ("form-type=competition", "open for tenders"), "award": ("form-type=result", "the result"),
    "direct": ("form-type=dir-awa-pre", "to be given without a call"), "contract-change": ("form-type=cont-modif", "a running contract was changed"),
    "correction": ("(form-type=change OR change-notice-version-identifier=*)", "changes or cancels an earlier notice"),
}
FORMS = {"planning": "planning", "competition": "call for tenders", "result": "award or other result", "dir-awa-pre": "contract to be given without a call", "cont-modif": "change of a running contract", "change": "correction of an earlier notice"}
_SHORT = (
    "publication-number", "publication-date", "form-type", "notice-type", "notice-title", "title-proc", "official-language", "buyer-name", "buyer-country", "classification-cpv", "deadline-receipt-request",
    "ojs-number", "notice-identifier", "notice-version", "procedure-identifier", "change-notice-version-identifier", "modification-previous-notice-identifier",
)
# What is asked for one notice, in the order it is printed: (the name of the line, the field, the field with its currency).
_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("title of the lots", "title-lot", ""), ("title of the parts", "title-part", ""), ("description", "description-proc", ""), ("description of the lots", "description-lot", ""), ("description of the parts", "description-part", ""),
    ("legal type of the buyer", "buyer-legal-type", ""), ("legal basis", "legal-basis", ""), ("procedure", "procedure-type", ""), ("accelerated", "procedure-accelerated", ""), ("competition terminated", "competition-termination-proc", ""),
    ("cpv", "classification-cpv", ""), ("nature", "contract-nature", ""), ("place of performance", "place-of-performance", ""), ("lots", "identifier-lot", ""),
    ("deadline for tenders or requests to take part", "deadline-receipt-request", ""),
    ("estimated value", "estimated-value-proc", "estimated-value-cur-proc"), ("estimated value of the lots", "estimated-value-lot", "estimated-value-cur-lot"), ("estimated value of the parts", "estimated-value-part", "estimated-value-cur-part"),
    ("maximum value of the framework, lots", "framework-maximum-value-lot", "framework-maximum-value-cur-lot"), ("value of the framework", "framework-value-notice", "framework-value-cur-notice"),
    ("total value", "total-value", "total-value-cur"), ("value of the result", "result-value-notice", "result-value-cur-notice"), ("value of the result, lots", "result-value-lot", "result-value-cur-lot"), ("value of the tenders named", "tender-value", "tender-value-cur"),
    ("result of the lots", "winner-selection-status", ""), ("why no award", "non-award-justification", ""), ("day of the award decision", "winner-decision-date", ""), ("day of the contract", "contract-conclusion-date", ""),
    ("submissions received, kind", "received-submissions-type-code", ""), ("submissions received, number", "received-submissions-type-val", ""),
    ("reason of the change", "change-reason-code", ""), ("reason of the change, in words", "change-reason-description", ""), ("what was changed", "change-description", ""),
    ("change of the contract", "modification-description", ""), ("reason of the change of the contract", "modification-reason-description", ""), ("documents", "document-url-lot", ""), ("tenders go to", "submission-url-lot", ""),
)
# Deadlines whose day and time stand in two fields.
_CLOCKS = (
    ("deadline for tenders", "deadline-receipt-tender-{}-lot"), ("deadline for requests to take part", "deadline-receipt-expressions-{}-lot"), ("deadline for questions", "deadline-receipt-answers-{}-lot"), ("opening of the tenders", "public-opening-{}-lot"),
)
_FREE_TEXT = frozenset({"title-lot", "title-part", "description-proc", "description-lot", "description-part", "change-reason-description", "change-description", "modification-description", "modification-reason-description"})
_MAIL = re.compile(r"[^\s@<>()\[\],;:]+@[^\s@<>()\[\],;:]+\.\w+")
_PHONE = re.compile(r"(?:\+|(?<![\w/.,-])00[1-9])\d[\d ()./-]{6,}\d|\b(?:tel|tlf|tél|telefon\w*|tel[eé]fono|t[eé]l[eé]phone|phone|mobile|m[oó]vil|fax)\b[\s.:º°-]{0,5}\(?\d[\d ()./-]{5,}\d", re.I)
_UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"


def _number(text: str) -> str:
    """123456-2024, also from the older way to cite, 2020/S 127-310700."""
    text = " ".join(text.split())
    if m := re.fullmatch(r"(?P<n>\d{1,8})-(?P<y>\d{4})|(?P<y2>\d{4})/S ?\d{1,3}-(?P<n2>\d{1,8})", text):
        return f"{int(m['n'] or m['n2'])}-{m['y'] or m['y2']}"
    die(f"{text!r} is not the number of a notice: it looks like 123456-2024 or 2020/S 127-310700", EXIT_USAGE, tool=TOOL)
    raise AssertionError("unreachable")


def _ask(query: str, fields: Iterable[str], limit: int) -> tuple[list[dict[str, Any]], int, dict[str, str], bytes]:
    """(notices, how many there are, headers, body). Anything but a whole list in the known form ends the command."""
    question = {"query": query, "fields": list(fields), "limit": limit, "scope": "ALL"}
    status, body, headers, _ = cached_get(API, json_body=question, headers={"Accept": "application/json"}, ttl_s=FRESH_S, min_interval_s=1.0, largest=20_000_000, tool=TOOL)
    try:
        data = json.loads(body.decode("utf-8"), parse_float=_Number, parse_int=_Number)
    except ValueError:
        data = None
    if status != 200 or not isinstance(data, dict):
        about = data.get("error") if isinstance(data, dict) and isinstance(data.get("error"), dict) else {}
        if status == 400 and about.get("type") == "QUERY_UNSUPPORTED_FIELD_VALUE":
            die(f"TED does not know {about.get('fieldValue')!r} as a {about.get('fieldName')}", EXIT_USAGE, tool=TOOL)
        die(f"TED HTTP {status}: {_flat(data.get('message'))[:240] if isinstance(data, dict) else 'the answer is not JSON'}", EXIT_UPSTREAM, tool=TOOL)
    notices, total = data.get("notices"), str(data.get("totalNoticeCount"))
    if data.get("timedOut") is not False or not isinstance(notices, list) or not total.isdigit() or len(notices) != min(int(total), limit):
        die("TED sent no list of notices, or one that was cut: ask again later", EXIT_UPSTREAM, tool=TOOL)
    for n in notices:
        if not isinstance(n, dict) or not re.fullmatch(r"\d+-\d{4}", str(n.get("publication-number"))) or not re.match(r"\d{4}-\d\d-\d\d", str(n.get("publication-date"))) or not n.get("form-type") or not _languages(n):
            die("TED answered with a notice in a form that Fazan does not know: nothing was shown or saved", EXIT_UPSTREAM, tool=TOOL)
    return notices, int(total), headers, body


def _languages(n: dict[str, Any]) -> list[str]:
    told = n.get("official-language")
    return [str(x).upper() for x in (told if isinstance(told, list) else [told]) if x]


def _values(value: Any, lang: str) -> list[str]:
    """The values of a field. A text comes in the language asked, or in the one it has, which is then named."""
    if isinstance(value, dict):
        named = {str(k).upper(): v for k, v in value.items()}
        if lang in named:
            return _values(named[lang], lang)
        return [f"[{k}] {v}" for k, found in list(named.items())[:1] for v in _values(found, lang)]
    if isinstance(value, bool):
        return [str(value).lower()]
    return [v for x in value for v in _values(x, lang)] if isinstance(value, list) else [_flat(value)] if _flat(value) else []


def _joined(values: list[str]) -> str:
    if len(set(values)) == 1 and len(values) > 1:
        return f"{values[0]} (the same {len(values)} times)"
    return "; ".join(values[:MAX_VALUES]) + (f"; and {len(values) - MAX_VALUES} more" if len(values) > MAX_VALUES else "")


def _without_contacts(text: str) -> str:
    return _PHONE.sub("[phone number left out]", _MAIL.sub("[mail address left out]", text))


def _title(n: dict[str, Any], lang: str) -> str:
    """The buyer's title. An old notice has only one that TED made from the country and the subject."""
    return _without_contacts("; ".join(_values(n.get("title-proc"), lang) or _values(n.get("notice-title"), lang))) or UNSTATED


def _day(n: dict[str, Any]) -> str:
    return str(n["publication-date"])[:10]


def _kind(n: dict[str, Any]) -> str:
    form = str(n["form-type"])
    return f"{FORMS.get(form, form)}{', and changes an earlier notice' if n.get('change-notice-version-identifier') else ''} ({form}, {n.get('notice-type') or 'no type'})"


def _old(n: dict[str, Any]) -> bool:
    """Whether a notice has the form used before eForms."""
    return not n.get("notice-identifier")


def _clock(value: str, old: bool = False) -> str:
    """A deadline as TED gives it. One without a time or a zone says so. The old forms asked for the local time, and the service adds the
    offset of Luxembourg to it for every country: 100 Irish, Finnish or Romanian calls of September 2020 have +02:00."""
    m = re.fullmatch(r"(\d{4}-\d\d-\d\d)(?:T(\d\d:\d\d)(?::\d\d(?:\.\d+)?)?)?(Z|[+-]\d\d:\d\d)?", value)
    if not m:
        return value
    zone = "UTC" if m[3] == "Z" else f"UTC{m[3]}" if m[3] else "time zone unstated"
    if old and m[3]:
        zone = f"local time; TED's service adds {zone}"
    return f"{m[1]} {m[2]} ({zone})" if m[2] else f"{m[1]} (time unstated)"


def _deadlines(n: dict[str, Any], lang: str) -> list[tuple[str, str]]:
    out = []
    for name, field in _CLOCKS:
        days, times = (_values(n.get(field.format(part)), lang) for part in ("date", "time"))
        if days and len(days) == len(times):
            days = [_clock(f"{d[:10]}T{t}") for d, t in zip(days, times)]
        elif times:  # which time belongs to which day cannot be told
            out.append((f"{name}, times without their day", _joined(times)))
            days = [d[:10] for d in days]
        else:
            days = [f"{d[:10]} (time unstated)" for d in days]
        out += [(name, _joined(days))] if days else []
    return out


# ---------------- search ----------------


def _words(text: str) -> str:
    """The words as TED's query language wants them, each in quotation marks, so that none of them can be read as a command."""
    parts = [" ".join(re.sub(r"[^\w\s.&'’/-]", " ", a or b).split()) for a, b in re.findall(r'"([^"]*)"|([^\s"]+)', text)]
    return " ".join(f'"{p}"' for p in parts if re.search(r"\w", p))


def cmd_search(a: argparse.Namespace) -> None:
    if not 1 <= a.limit <= MAX_ROWS:
        die(f"--limit must be from 1 to {MAX_ROWS}", EXIT_USAGE, tool=TOOL)
    asked = []
    for given, field in ((a.query, "FT"), (a.buyer, "buyer-name")):
        if given and not _words(given):
            die(f"{given!r} has no word to look for", EXIT_USAGE, tool=TOOL)
        asked += [f"{field}~({_words(given)})"] if given else []
    country = ""
    if a.country:
        country = COUNTRIES.get(a.country.upper(), a.country.upper())
        if not re.fullmatch(r"[A-Z]{3}", country):
            die(f"--country is a code such as ES, DE or NO, got {a.country!r}", EXIT_USAGE, tool=TOOL)
        asked.append(f"buyer-country={country}")
    if a.cpv:
        if not (m := re.fullmatch(r"(\d{2,8})(?:-\d)?", a.cpv)):
            die(f"--cpv is a code of the common procurement vocabulary, such as 90610000 or 9061, got {a.cpv!r}", EXIT_USAGE, tool=TOOL)
        asked.append(f"classification-cpv={m[1].ljust(8, '0')}")
    first, last = _check_date8(a.frm, "--from"), _check_date8(a.to, "--to")
    if first and last and first > last:
        die("--from is after --to", EXIT_USAGE, tool=TOOL)
    if not asked:
        die("give words, --buyer, --country or --cpv", EXIT_USAGE, tool=TOOL)
    asked += [KINDS[a.kind][0]] if a.kind else []
    asked += [f"publication-date>={first}"] if first else []
    asked += [f"publication-date<={last}"] if last else []
    notices, total, *_ = _ask(" AND ".join(asked) + " SORT BY publication-date DESC", _SHORT, a.limit)
    if not notices:
        die(f"No notice in TED fits. {NATIONAL}", EXIT_NOT_FOUND, tool=TOOL)
    for n in notices:
        day = _day(n).replace("-", "")
        if (country and country not in _values(n.get("buyer-country"), "")) or (first and day < first) or (last and day > last):
            die("TED answered with a notice outside the country or the period: the search ignored a condition", EXIT_UPSTREAM, tool=TOOL)
    for n in notices:
        number, lang = str(n["publication-number"]), _languages(n)[0]
        _row(
            number=number, published=_day(n), kind=_kind(n), title=_title(n, lang), language=lang, buyer=_joined(list(dict.fromkeys(_values(n.get("buyer-name"), lang)))), country=_joined(list(dict.fromkeys(_values(n.get("buyer-country"), "")))),
            cpv=list(dict.fromkeys(_values(n.get("classification-cpv"), "")))[:5], deadline=[_clock(d, _old(n)) for d in dict.fromkeys(_values(n.get("deadline-receipt-request"), ""))][:5],
            corrects=n.get("change-notice-version-identifier"), citation_url=f"{SITE}en/notice/-/detail/{number}", fetch=f"fazan law ted text {number}",
        )
    info(f"{total} found, {len(notices)} shown, newest first. A deadline can have been moved by a later notice: `text` looks for one", tool=TOOL)
    info(NATIONAL, tool=TOOL)


# ---------------- one notice ----------------


def _own_ids(n: dict[str, Any]) -> set[str]:
    """The names under which a later notice points to this one."""
    number, uuid = str(n["publication-number"]), str(n.get("notice-identifier") or "")
    version = str(n.get("notice-version") or "")
    return {number} | ({f"{uuid}-{int(version):02d}"} if re.fullmatch(_UUID, uuid) and version.isdigit() else set())


def _points_to(n: dict[str, Any]) -> set[str]:
    return {i for field in ("change-notice-version-identifier", "modification-previous-notice-identifier") for v in _values(n.get(field), "") if (i := v.lower()) and re.fullmatch(rf"\d+-\d{{4}}|{_UUID}-\d+", i)}


def _old_name(n: dict[str, Any]) -> str:
    """How texts cite a notice: 2020/S 127-310700. Older notices name each other in no field, only so."""
    number, year = str(n["publication-number"]).split("-")
    issue = re.fullmatch(r"(\d+)/(\d{4})", str(n.get("ojs-number") or ""))
    return f"{year}/S {int(issue[1]):03d}-{int(number):06d}" if issue and issue[2] == year else ""


def _related(notice: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    """(the other notices of this procedure, oldest first; how many more there are). Links are followed three steps: a call, its correction, and the award after it."""
    known: dict[str, dict[str, Any]] = {str(notice["publication-number"]): notice}
    asked: set[str] = set()
    formal, more = [notice], 0
    for _ in range(3):
        terms = set()
        for n in formal:
            for i in _own_ids(n):
                terms |= {f"change-notice-version-identifier={i}", f"modification-previous-notice-identifier={i}"}
            for i in _points_to(n):
                terms.add(f"publication-number={i}" if re.fullmatch(r"\d+-\d{4}", i) else f"notice-identifier={i.rpartition('-')[0]}")
            if re.fullmatch(_UUID, procedure := str(n.get("procedure-identifier") or "")):
                terms.add(f"procedure-identifier={procedure}")
            if name := _old_name(n):
                terms.add(f'FT~"{name}"')
        if not (new := sorted(terms - asked)):
            break
        asked |= {*new}
        found, total, *_ = _ask(" OR ".join(new) + " SORT BY publication-date DESC", _SHORT, MAX_RELATED)
        more += total - len(found)
        fresh = [n for n in found if str(n["publication-number"]) not in known]
        known |= {str(n["publication-number"]): n for n in fresh}
        # A notice that only cites this one can belong to another procedure, so its own links are not followed.
        formal = [n for n in fresh if any(_linked(n, k) for k in known.values() if k is not n)]
    del known[str(notice["publication-number"])]
    return sorted(known.values(), key=lambda n: (_day(n), int(str(n["publication-number"]).split("-")[0]))), more


def _linked(a: dict[str, Any], b: dict[str, Any]) -> bool:
    same = a.get("procedure-identifier") and a.get("procedure-identifier") == b.get("procedure-identifier")
    return bool(same or _points_to(a) & _own_ids(b) or _points_to(b) & _own_ids(a))


def _relation(other: dict[str, Any], notice: dict[str, Any]) -> str:
    changes = {v.lower() for v in _values(other.get("change-notice-version-identifier"), "")}
    if changes & _own_ids(notice):
        return "changes or cancels this notice"
    if {v.lower() for v in _values(notice.get("change-notice-version-identifier"), "")} & _own_ids(other):
        return "this notice changes or cancels it"
    if _points_to(other) & _own_ids(notice):
        return "is on a change of the contract of this notice"
    if _points_to(notice) & _own_ids(other):
        return "this notice is on a change of its contract"
    if other.get("procedure-identifier") and other.get("procedure-identifier") == notice.get("procedure-identifier"):
        return "same procedure"
    return "linked through another notice of the list, or its text names one of them"


def _link(n: dict[str, Any], form: str, lang: str) -> str:
    links = n.get("links")
    found = str(((links.get(form) if isinstance(links, dict) else None) or {}).get(lang) or "")
    return found if found.startswith(SITE) else ""


def cmd_text(a: argparse.Namespace) -> None:
    number = _number(a.number)
    fields = dict.fromkeys([*_SHORT, *(f for _, f, _ in _FIELDS), *(c for *_, c in _FIELDS if c), *(f.format(part) for _, f in _CLOCKS for part in ("date", "time"))])
    found, _, headers, body = _ask(f"publication-number={number}", fields, 1)
    if not found:
        die(f"TED has no notice {number}. {NATIONAL}", EXIT_NOT_FOUND, tool=TOOL)
    n = found[0]
    if str(n["publication-number"]) != number:
        die(f"TED answered with {n['publication-number']} instead of {number}: nothing was saved", EXIT_UPSTREAM, tool=TOOL)
    written = _languages(n)
    lang = (a.lang or written[0]).upper()
    if lang not in written:
        die(f"notice {number} was written in {', '.join(written)}, not in {lang}: TED has no other version of its text", EXIT_USAGE, tool=TOOL)
    old = _old(n)
    others, more = _related(n)

    lines = [
        ("notice", number), ("published", _day(n)), ("kind", _kind(n)), ("title made by TED from the country and the subject" if not n.get("title-proc") else "title", _title(n, lang)),
        ("buyer", _joined(list(dict.fromkeys(_values(n.get("buyer-name"), lang)))) or UNSTATED), ("country of the buyer", _joined(list(dict.fromkeys(_values(n.get("buyer-country"), "")))) or UNSTATED),
    ]
    for name, field, currency in _FIELDS:
        values = _values(n.get(field), lang)
        if field in _FREE_TEXT:
            values = [_without_contacts(v) for v in values]
        if field == "deadline-receipt-request":
            values = [_clock(v, old) for v in values]
        if field in ("classification-cpv", "contract-nature", "place-of-performance"):
            values = list(dict.fromkeys(values))
        if currency and values:
            units = _values(n.get(currency), "")
            if len(units) == len(values):
                values = [f"{v} {u}" for v, u in zip(values, units)]
            elif len(set(units)) == 1:
                values = [f"{v} {units[0]}" for v in values]
            else:
                values = [f"{v} (currency not clear: {', '.join(dict.fromkeys(units)) or 'none given'})" for v in values]
        lines += [(name, _joined(values))] if values else []
        if field == "deadline-receipt-request":
            lines += _deadlines(n, lang)
    lines += [(name, value) for name, value in (("procedure identifier", _flat(n.get("procedure-identifier"))), ("changes the notice", _flat(n.get("change-notice-version-identifier"))), ("issue of the Official Journal S", _flat(n.get("ojs-number")))) if value]

    after = lambda o: (_day(o), int(str(o["publication-number"]).split("-")[0])) > (_day(n), int(number.split("-")[0]))  # noqa: E731
    fixes = [o for o in others if after(o) and (o.get("change-notice-version-identifier") or o["form-type"] == "change")]
    listed = ", ".join(f"{o['publication-number']} of {_day(o)}" for o in fixes)
    gaps = [f"Later notices on this procedure change or cancel an earlier one: {listed}. Read them before you rely on a date or a value here"] if fixes else []
    if more:
        gaps.append(f"{more} more notices are linked to this one and were not looked at")
    if old:
        gaps.append("This notice has the form used before eForms. TED's service gives only its main fields, and neither its full text nor the notice that it corrects: open the official page for them")
    notes = [
        *(f"{g}." for g in gaps), "These are facts and no law. Only the notice on TED is the source: this file holds its main fields, in the words of the buyer and with names of the lines by Fazan.",
        *([f"The notice was also written in {', '.join(x for x in written if x != lang)}. This file has the text in {lang}: add --lang for another."] if len(written) > 1 else []),
        "Values with several entries stand in the order TED gives them. That order does not show which lot each one belongs to: see the official page.",
        *(["A time marked as local is that of the country of the buyer, as the old form asked. The offset beside it is that of Luxembourg, which TED's service adds for every country: do not reckon with it."] if any(map(_old, (n, *others))) else []),
        *([] if old else ["A time has the offset from UTC that the buyer gave. It can differ from the clock of that place on that day: check it in the documents."]),
        "No names or contact data of persons were asked for, and the winner is not named, since it can be a person. A name in the running text can still stand here.",
    ]
    html = _link(n, "html", lang) or f"{SITE}en/notice/-/detail/{number}"
    day = local_day(headers[RETRIEVED_AT])
    blocks = [("Notice", lines)]
    for o in others:
        own = _languages(o)[0]
        due = [_clock(d, _old(o)) for d in _values(o.get("deadline-receipt-request"), "")]
        blocks.append((f"Other notice {o['publication-number']}", [
            ("published", _day(o)), ("kind", _kind(o)), ("link", _relation(o, n)), ("title", _title(o, own)), *([("deadline for tenders or requests to take part", _joined(due))] if due else []), ("page", f"{SITE}en/notice/-/detail/{o['publication-number']}"),
        ]))
    write_artifact(
        a.out, f"TED_{number}{f'_{lang}' if a.lang else ''}.md",
        page(f"{number}: {_title(n, lang)}", {
            "Notice": number, "Published": _day(n), "Language": lang, "Asked on": f"{day[:4]}-{day[4:6]}-{day[6:]}", "Source": "TED, supplement to the Official Journal of the EU", "Official page": html,
            "PDF": _link(n, "pdf", lang), "XML": _link(n, "xml", "MUL"), "Other notices found": str(len(others)),
        }, notes, blocks),
        kind="document", source_url=API, retrieved_at=headers[RETRIEVED_AT], source_bytes=body, citation_url=html, version_or_as_of=_day(n).replace("-", ""),
        extra={
            "id": number, "jurisdiction": "eu", "official": True, "title": _title(n, lang), "text_language": lang, "notice_kind": str(n["form-type"]), "procedure": n.get("procedure-identifier"), "other_notices": [str(o["publication-number"]) for o in others],
            "changed_by": [str(o["publication-number"]) for o in fixes], "identity": "confirmed", "format": "markdown_from_json", "told_later": [], "gaps": gaps,
        },
    )
    for gap in gaps:
        info(f"{'WARNING: ' if fixes and gap is gaps[0] else ''}{gap}", tool=TOOL)


def add_parser(top: Any) -> None:
    about = "EU public procurement notices (TED): calls for tenders, awards, corrections. No law"
    group = top.add_parser("ted", help=about, description=f"{about}. {NATIONAL}").add_subparsers(dest="cmd", required=True)

    p = group.add_parser("search", help="Find notices, newest first", description="Find notices, newest first. Example: fazan law ted search \"limpieza viaria\" --country ES --from 2025-06-01 --to 2025-06-30")
    p.add_argument("query", nargs="?", default="", help="Words anywhere in the notice, all needed; \"a phrase\" in quotation marks. In the language of the buyer")
    p.add_argument("--country", help="Country of the buyer: ES, DE, NO")
    p.add_argument("--buyer", help="Words in the name of the buyer")
    p.add_argument("--kind", choices=sorted(KINDS), help="; ".join(f"{k}: {what}" for k, (_, what) in KINDS.items()))
    p.add_argument("--cpv", help="Subject code, with all below it: 90610000 or 9061")
    p.add_argument("--from", dest="frm", metavar="YYYY-MM-DD", help="Published on or after")
    p.add_argument("--to", metavar="YYYY-MM-DD", help="Published on or before")
    p.add_argument("--limit", type=int, default=10, help=f"Default 10, at most {MAX_ROWS}")
    p.set_defaults(fn=cmd_search)

    p = group.add_parser("text", help="Save one notice, with later corrections and the other notices of its procedure", description="Save one notice, with the other notices of its procedure. Example: fazan law ted text 123456-2024")
    p.add_argument("number", help="123456-2024, or 2020/S 127-310700")
    p.add_argument("--lang", help="For a notice written in several languages: FRA, NLD")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
