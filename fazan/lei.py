"""Companies and other bodies in the Global LEI Index of GLEIF: find one by name, and save the record of one LEI.

Registered as `fazan law lei ...` by fazan/law.py. These are facts and no law. The index holds only who has an LEI, as reported by the
entity and compared with the national register by the issuer of the number. It shows today's record, so the day is saved with it.
"""
from __future__ import annotations

import argparse
import json
import re
from typing import Any

from fazan import passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info, write_artifact
from fazan._law import FRESH_S
from fazan.es_sources import _row
from fazan.stored import local_day
from fazan.us_data import NOTE, _flat

TOOL = "law"
API = "https://api.gleif.org/api/v1/"
PAGE = "https://search.gleif.org/#/record/"
MAX_ROWS = 50
UNSTATED = "unstated"  # `check` would take "not stated" for the "not" of the sentence after it
ONLY_WITH_LEI = "Only who has an LEI is in this index, so \"not found\" does not show that a company does not exist. For a legal question ask the national register."
# What the state of the registration means. It is about the number, not about the company.
REGISTRATION = {
    "ISSUED": "",
    "LAPSED": "The registration of the LEI has lapsed: nobody renewed it in time, so the data can be old. That does not mean that the company is gone.",
    "RETIRED": "The LEI is retired: the entity was reported as ended. See the entity status and the events.",
    "MERGED": "The LEI was closed because the entity was merged into another one. See the successor.",
    "DUPLICATE": "This LEI is a duplicate: the same entity has another LEI, which counts. See the successor.",
    "ANNULLED": "This LEI was annulled: it was given in error. Do not rely on this record.",
    "CANCELLED": "The registration of this LEI was cancelled before it was finished. Do not rely on this record.",
    "TRANSFERRED": "The LEI moved to another issuer.",
    "PENDING_TRANSFER": "The LEI is moving to another issuer.",
    "PENDING_ARCHIVAL": "The LEI is moving to another issuer.",
    "PENDING_VALIDATION": "The issuer has not yet checked this record.",
}
# Why an entity reports no parent. "Parent" is who draws up the consolidated accounts.
NO_PARENT = {
    "NO_LEI": "the parent has no LEI",
    "NATURAL_PERSONS": "it is controlled by natural persons, without an entity between them that consolidates",
    "NON_CONSOLIDATING": "the entity that controls it need not draw up consolidated accounts",
    "NO_KNOWN_PERSON": "no person is known who controls it, for example because its shares are widely held",
    "NON_PUBLIC": "the information is not public, and the entity did not agree to show it",
    "BINDING_LEGAL_COMMITMENTS": "legal commitments forbid to show it",
    "LEGAL_OBSTACLES": "the law forbids to show it",
    "CONSENT_NOT_OBTAINED": "the parent did not agree",
    "DISCLOSURE_DETRIMENTAL": "showing it would do harm, says the entity",
    "DETRIMENT_NOT_EXCLUDED": "harm from showing it could not be excluded, says the entity",
}


def page(title: str, head: dict[str, str], notes: list[str], blocks: list[tuple[str, list[tuple[str, str]]]]) -> str:
    """A saved record: the head, our notes, which nobody may quote, and blocks of lines `field: value`."""
    return "\n".join([
        f"# {title}\n", "".join(f"- **{k}:** {v}\n" for k, v in head.items() if v), "---\n", "\n".join(f"{NOTE}{n}\n" for n in notes), f"{passages.ROWS}\n",
        *(f"### {name}\n\n" + "\n".join(f"{field}: {value}\n" for field, value in lines) for name, lines in blocks),
    ])


def is_lei(text: str) -> bool:
    """Whether the two check digits fit (ISO 17442: letters as 10 to 35, the whole number modulo 97 is 1)."""
    return bool(re.fullmatch(r"[0-9A-Z]{18}[0-9]{2}", text)) and int("".join(str(int(c, 36)) for c in text)) % 97 == 1


def _lei(text: str) -> str:
    lei = re.sub(r"[\s-]", "", text).upper()
    if not is_lei(lei):
        die(f"{text!r} is no LEI: it needs 20 letters and digits, and the last two have to fit the others. Look for a typing error, or use `fazan law lei search \"<name>\"`", EXIT_USAGE, tool=TOOL)
    return lei


def _ask(path: str, params: dict[str, str] | None = None) -> tuple[int, dict[str, Any], dict[str, str], str, bytes]:
    status, body, headers, url = cached_get(API + path, params=params, headers={"Accept": "application/vnd.api+json"}, ttl_s=FRESH_S, min_interval_s=1.0, largest=5_000_000, tool=TOOL)
    try:
        data = json.loads(body.decode("utf-8"))
    except ValueError:
        data = None
    if not isinstance(data, dict) or status not in (200, 404):
        die(f"GLEIF HTTP {status} for {path}: {_flat(data)[:240] if data else 'the answer is not JSON'}", EXIT_UPSTREAM, tool=TOOL)
    return status, data, headers, url, body


def _one(path: str, kind: str) -> dict[str, Any]:
    """Something that the record says exists. When it does not come, the command stops: a parent must not look like no parent."""
    status, data, *_ = _ask(path)
    found = data.get("data")
    if status != 200 or not isinstance(found, dict) or found.get("type") != kind or not found.get("id") or not isinstance(found.get("attributes"), dict):
        die(f"GLEIF HTTP {status}: no {kind} at {path}, though the record names it: nothing was saved", EXIT_UPSTREAM, tool=TOOL)
    return found


def _known(record: Any) -> dict[str, Any]:
    """A record in the form this module can read. A field that is missing must not look like one that is empty."""
    try:
        about = record["attributes"]
        entity, registration = about["entity"], about["registration"]
        fits = record["type"] == "lei-records" and about["lei"] == record["id"] and is_lei(record["id"]) and isinstance(record["relationships"], dict) and all(
            isinstance(v, str) and v for v in (entity["legalName"]["name"], entity["status"], registration["status"], entity["legalAddress"]["country"])
        ) and {"otherNames", "headquartersAddress", "registeredAt", "registeredAs", "legalForm", "successorEntities", "eventGroups"} <= {*entity}
    except (KeyError, TypeError):
        fits = False
    if not fits:
        die("GLEIF answered with a record in a form that Fazan does not know: nothing was shown or saved", EXIT_UPSTREAM, tool=TOOL)
    return record


def _names(entity: dict[str, Any]) -> list[tuple[str, str]]:
    return [(_flat(n.get("name")), str(n.get("type") or UNSTATED)) for n in [*(entity["otherNames"] or []), *(entity.get("transliteratedOtherNames") or [])]]


def _address(a: dict[str, Any] | None) -> str:
    a = a or {}
    return ", ".join(p for p in (*map(_flat, a.get("addressLines") or []), _flat(a.get("postalCode")), _flat(a.get("city")), _flat(a.get("region")), _flat(a.get("country"))) if p) or UNSTATED


def cmd_search(a: argparse.Namespace) -> None:
    # A comma means "or" there and an exclamation mark "not": "Kites, S.A." would find every S.A.
    name = " ".join(w.strip("-") for w in re.sub(r"[^\w\s.&'’´/-]", " ", a.name).split() if w.strip("-"))
    if not re.search(r"\w", name):
        die("give the name of the company", EXIT_USAGE, tool=TOOL)
    if not 1 <= a.limit <= MAX_ROWS:
        die(f"--limit must be from 1 to {MAX_ROWS}", EXIT_USAGE, tool=TOOL)
    country = (a.country or "").upper()
    if country and not re.fullmatch(r"[A-Z]{2}", country):
        die(f"--country is a code of two letters, such as ES or GB, got {a.country!r}", EXIT_USAGE, tool=TOOL)
    status, data, *_ = _ask("lei-records", {"filter[entity.names]": name, **({"filter[entity.legalAddress.country]": country} if country else {}), "page[size]": str(a.limit)})
    rows = data.get("data")
    try:
        total = data["meta"]["pagination"]["total"]
    except (KeyError, TypeError):
        total = None
    if status != 200 or not isinstance(rows, list) or not isinstance(total, int) or len(rows) != min(total, a.limit):
        die(f"GLEIF HTTP {status}: no list of records, or one that was cut", EXIT_UPSTREAM, tool=TOOL)
    where = f" in {country}" if country else ""
    if not rows:
        die(f"No name{where} has all the words of {name!r}. Words and accents have to be written as in the register: try fewer words. {ONLY_WITH_LEI}", EXIT_NOT_FOUND, tool=TOOL)
    for record in map(_known, rows):
        entity, lei = record["attributes"]["entity"], record["id"]
        if country and entity["legalAddress"]["country"] != country:
            die(f"GLEIF answered with an entity outside {country}: the search ignored the country", EXIT_UPSTREAM, tool=TOOL)
        _row(
            lei=lei, name=_flat(entity["legalName"]["name"]), other_names=[n for n, _ in _names(entity)], country=entity["legalAddress"]["country"], city=_flat(entity["legalAddress"].get("city")),
            register_number=entity["registeredAs"], entity_status=entity["status"], registration_status=record["attributes"]["registration"]["status"], citation_url=PAGE + lei, fetch=f"fazan law lei text {lei}",
        )
    info(f"{total} found for {name!r}{where}, {len(rows)} shown", tool=TOOL)
    if total > 1:
        info("Names alike can belong to different companies. Fazan chooses none: compare the country and the register number with your papers", tool=TOOL)
    info(ONLY_WITH_LEI, tool=TOOL)


def _parent(lei: str, which: str, links: Any) -> tuple[list[tuple[str, str]], str]:
    """The lines on one parent, and its LEI."""
    links = links["links"] if isinstance(links, dict) and isinstance(links.get("links"), dict) else {}
    path = f"lei-records/{lei}/{which}-parent"
    if "relationship-record" in links:
        about = _one(f"{path}-relationship", "relationship-records")["attributes"]
        relation = about.get("relationship") or {}
        parent = _known(_one(path, "lei-records"))
        if (relation.get("startNode") or {}).get("id") != lei or (relation.get("endNode") or {}).get("id") != parent["id"]:
            die(f"GLEIF answered with the parent of another entity than {lei}: nothing was saved", EXIT_UPSTREAM, tool=TOOL)
        entity, since = parent["attributes"]["entity"], [p for p in relation.get("periods") or [] if p.get("type") == "RELATIONSHIP_PERIOD"]
        return [
            ("name", _flat(entity["legalName"]["name"])), ("lei", parent["id"]), ("country", entity["legalAddress"]["country"]), ("status of the relation", str(relation.get("status") or UNSTATED)),
            ("relation from", "; ".join(f"{p.get('startDate') or UNSTATED} to {p.get('endDate') or 'an end unstated'}" for p in since) or UNSTATED),
            ("status of this report", str((about.get("registration") or {}).get("status") or UNSTATED)), ("last update of this report", str((about.get("registration") or {}).get("lastUpdateDate") or UNSTATED)),
        ], parent["id"]
    if "reporting-exception" in links:
        about = _one(f"{path}-reporting-exception", "reporting-exceptions")["attributes"]
        if about.get("lei") != lei or not about.get("reason"):
            die(f"GLEIF gave no reason for the missing parent of {lei}: nothing was saved", EXIT_UPSTREAM, tool=TOOL)
        return [("reported", "none"), ("reason", about["reason"])], ""
    return [("reported", "none, and the record gives no reason")], ""


def cmd_text(a: argparse.Namespace) -> None:
    lei = _lei(a.lei)
    status, data, headers, url, body = _ask(f"lei-records/{lei}")
    if status == 404:
        if lei not in str(data.get("message")):
            die(f"GLEIF HTTP 404 without a word on {lei}: {_flat(data)[:240]}", EXIT_UPSTREAM, tool=TOOL)
        die(f"The index has no record of {lei}. {ONLY_WITH_LEI}", EXIT_NOT_FOUND, tool=TOOL)
    record = _known(data.get("data"))
    if record["id"] != lei:
        die(f"GLEIF answered with {record['id']} instead of {lei}: nothing was saved", EXIT_UPSTREAM, tool=TOOL)
    entity, registration = record["attributes"]["entity"], record["attributes"]["registration"]

    form, register = entity["legalForm"] or {}, entity["registeredAt"] or {}
    form_name = _flat(form.get("other"))
    if form.get("id") and form["id"] not in ("8888", "9999"):  # these two mean "see the words given"
        form_name = "; ".join(_flat(n.get("localName")) for n in _one(f"entity-legal-forms/{form['id']}", "entity-legal-forms")["attributes"].get("names") or [] if n.get("localName"))
    office = {}
    if register.get("id") and not register["id"].startswith("RA99"):  # RA888888 and RA999999 stand for no register
        office = _one(f"registration-authorities/{register['id']}", "registration-authorities")["attributes"]
    register_name = " / ".join(dict.fromkeys(_flat(office.get(k)) for k in ("localName", "internationalName", "localOrganizationName") if office.get(k))) or _flat(register.get("other"))

    lines = [
        ("lei", lei), ("legal name", _flat(entity["legalName"]["name"])), *((f"other name ({kind})", name) for name, kind in _names(entity)),
        ("category", str(entity.get("category") or UNSTATED)), ("legal form", form_name or UNSTATED), ("jurisdiction", str(entity.get("jurisdiction") or UNSTATED)),
        ("register", register_name or UNSTATED), ("website of the register", _flat(office.get("website")) or UNSTATED), ("number in the register", _flat(entity["registeredAs"]) or UNSTATED),
        ("legal address", _address(entity["legalAddress"])), ("headquarters address", _address(entity["headquartersAddress"])), ("created", str(entity.get("creationDate") or UNSTATED)), ("entity status", entity["status"]),
    ]
    ended = entity.get("expiration") or {}
    lines += [(f"end: {k}", str(ended[k])) for k in ("date", "reason") if ended.get(k)]
    for successor in entity["successorEntities"] or []:
        named = _flat(successor.get("name"))
        if heir := successor.get("lei"):
            named = f"{named or _flat(_known(_one(f'lei-records/{_lei(heir)}', 'lei-records'))['attributes']['entity']['legalName']['name'])} (LEI {heir})"
        lines.append(("successor", named or UNSTATED))
    events = [e for group in entity["eventGroups"] or [] for e in group.get("events") or []]
    lines += [
        (f"event {e.get('type')}", f"effective {e.get('effectiveDate') or UNSTATED}, {e.get('status') or UNSTATED}, recorded {e.get('recordedDate') or UNSTATED}")
        for e in sorted(events, key=lambda e: str(e.get("effectiveDate")), reverse=True)
    ]
    state = registration["status"]
    lines += [
        ("registration status", state), ("first registered", str(registration.get("initialRegistrationDate") or UNSTATED)), ("last update", str(registration.get("lastUpdateDate") or UNSTATED)),
        ("next renewal due", str(registration.get("nextRenewalDate") or UNSTATED)), ("compared with a register", str(registration.get("corroborationLevel") or UNSTATED)),
    ]
    direct, direct_lei = _parent(lei, "direct", record["relationships"].get("direct-parent"))
    ultimate, ultimate_lei = _parent(lei, "ultimate", record["relationships"].get("ultimate-parent"))

    told = [t for t in (
        REGISTRATION.get(state, f"Fazan does not know the registration status {state}: look it up at GLEIF."),
        "" if entity["status"] == "ACTIVE" else "The entity is reported as no longer active. The events say why, where a reason was given." if entity["status"] == "INACTIVE" else f"The entity status is {entity['status']}, so the record does not say whether the entity is active.",
        "Nobody compared the data with a register: they are what the entity said." if registration.get("corroborationLevel") == "ENTITY_SUPPLIED_ONLY" else "",
        "This is the business of one person: use no more of it than the question needs." if entity.get("category") == "SOLE_PROPRIETOR" else "",
    ) if t]
    reasons = dict.fromkeys(value for field, value in (*direct, *ultimate) if field == "reason")
    day = local_day(headers[RETRIEVED_AT])
    notes = [
        *told, "These are facts and no law. The record is that of the day it was asked and shows no earlier state. The national register named below is the source for legal questions.",
        "A parent is who draws up the consolidated accounts, as the entity reported it. The record gives no share of ownership.",
        *(f"{reason}, as the reason for reporting no parent, means: {NO_PARENT[reason]}." for reason in reasons if reason in NO_PARENT),
        "Times are in UTC. One late in the evening is mostly midnight in the country of the entity, so the day there is the next one.",
    ]
    write_artifact(
        a.out, f"LEI_{lei}.md",
        page(_flat(entity["legalName"]["name"]), {
            "LEI": lei, "Asked on": f"{day[:4]}-{day[4:6]}-{day[6:]}", "Index of": _flat(((data.get("meta") or {}).get("goldenCopy") or {}).get("publishDate")), "Source": "Global LEI Index, GLEIF (CC0)", "Citation URL": PAGE + lei,
        }, notes, [("Entity", lines), ("Direct parent", direct), ("Ultimate parent", ultimate)]),
        kind="document", source_url=url, retrieved_at=headers[RETRIEVED_AT], source_bytes=body, citation_url=PAGE + lei, version_or_as_of=day,
        # `check` prints the gaps of a record that has `told_later`.
        extra={
            "id": lei, "title": _flat(entity["legalName"]["name"]), "country": entity["legalAddress"]["country"], "register_number": entity["registeredAs"], "entity_status": entity["status"], "registration_status": state,
            "direct_parent": direct_lei or None, "ultimate_parent": ultimate_lei or None, "identity": "confirmed", "format": "markdown_from_json", **({"told_later": [], "gaps": told} if told else {}),
        },
    )
    for line in told:
        info(line, tool=TOOL)


def add_parser(top: Any) -> None:
    about = "Companies with an LEI (Global LEI Index): names, register number, status, successor, parent companies. No law"
    group = top.add_parser("lei", help=about, description=f"{about}. {ONLY_WITH_LEI}").add_subparsers(dest="cmd", required=True)

    p = group.add_parser("search", help="List the entities whose names have all these words", description="List the entities whose names, also former ones, have all these words. Names alike are listed and none is chosen. Example: fazan law lei search \"banco popular\" --country ES")
    p.add_argument("name")
    p.add_argument("--country", help="Country of the legal address, two letters: ES, GB, DE")
    p.add_argument("--limit", type=int, default=20, help=f"Default 20, at most {MAX_ROWS}")
    p.set_defaults(fn=cmd_search)

    p = group.add_parser("text", help="Save today's record of one LEI", description="Save today's record of one LEI. Example: fazan law lei text 5493001KJTIIGC8Y1R12")
    p.add_argument("lei", help="20 letters and digits")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
