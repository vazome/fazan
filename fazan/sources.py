"""Find the right official source and command for a law, court, web address, or public body, and save public documents.

`find` prints the official command or web address without guessing (`TOOL`, `GENERIC`, `PERSON`, `NO_TOOL`, `AMBIGUOUS`, `AGENT`, or `UNKNOWN`).
`find COUNTRY --law WORDS` prints a `LEAD` from an open dataset with the official address to read.
`get` downloads a public document; `add` files a document saved by hand, from a browser, or from a web archive after checking that it matches.
"""
from __future__ import annotations

import argparse
import contextlib
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import posixpath
import re
import shlex
import shutil
import subprocess
import tomllib
from typing import Any
import unicodedata
from urllib import robotparser
from urllib.parse import unquote, urlsplit

from fazan import _law, at_courts, be_courts, const_courts, cz_courts, de_courts, eba_qa, ee_courts, efta_court, eu, fr_courts, fr_judicial, hk_courts, icj, ie_courts, jp_courts, legalize, nl_courts, run_cli, se_courts, uk_tribunals, us_bia, us_cases, us_docs, us_ny_courts, us_scotus, us_state_courts, wipo_panels
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, now_iso, USER_AGENT, cached_get, die, info, rate_limit, safe_filename, write_artifact
from fazan.args import Parser
from fazan.pdfium import UNSURE
from fazan.act import BOE, EU_IN_BOE, EU_NUMBER, PLACES, STATES, REGIONS, recognise

TOOL = "sources"
REGISTRY = Path(__file__).resolve().parent / "registry"
# What an agent tries when `get` fails, cheapest first. The user is asked last.
NEXT_ROUTES = (
    "Next: `fazan archive fetch {url}`, then a browser you share with the user, then ask the user; "
    "store what you get with `fazan sources add FILE {url} --via ROUTE --expect WORDS`"
)
_CHALLENGE = re.compile(r"checking your browser|verify(?:ing)? (?:that )?you are (?:a )?human|just a moment|captcha|are you a robot|security service to protect itself|cloudflare ray id|you have been blocked|you (?:don't|do not) have permission to access.{1,800}on this server", re.I | re.S)
BODY_TABLE = "http://publications.europa.eu/resource/authority/corporate-body"

UN_SYMBOL = r"(?:E/C\.12|(?:CCPR|CAT|CEDAW|CERD|CRC|CRPD|CED|CMW)/C)/[\w./-]+"

# Beside the numbers of acts, which `act` knows: (scheme, pattern, example, answer, command or address). The first match wins; the tests match every example.
IDENTIFIERS = [
    ("ECLI", r"ECLI:EU:[CTF]:\d{4}:\d+", "ECLI:EU:C:2018:586", "TOOL", "fazan law eu text {id}"),
    ("ECLI", r"ECLI:CE:ECHR:\d{4}:[A-Z0-9]+", "ECLI:CE:ECHR:2019:0702JUD000409706", "TOOL", "fazan law hudoc text {id}"),
    ("HUDOC", r"00\d-\d+", "001-210077", "TOOL", "fazan law hudoc text {id}"),
    ("INFR", r"INFR\(\d{4}\)\d+", "INFR(2020)2221", "TOOL", 'fazan law eu infringements text "{id}"'),
    ("UN symbol", UN_SYMBOL, "CEDAW/C/75/D/138/2018", "TOOL", 'fazan law un text "{id}"'),
    ("UK tribunal", r"\[\d{4}\] (?:UKUT \d+(?: \((?:AAC|TCC)\))?|EAT \d+)", "[2023] UKUT 104 (AAC)", "TOOL", 'fazan law uk-tribunals text "{id}"'),
    # cases of the employment, employment appeal, administrative appeals, asylum support and residential property tribunals
    ("UK tribunal", r"(?:S/)?\d{7}/20\d\d|UKEAT(?:PA)?S?/\d{4}/\d\d(?:/\w{2,4})?|UA-\d{4}-(?:[A-Z]{2,3}-)?\d{6}-[A-Z]{1,5}|AS/\d\d/\d\d/\d{4,6}|[A-Z]{3}/\d\d[A-Z]{2}/[A-Z0-9]{3}/\d{4}/\d{4}", "2401491/2024", "TOOL", "fazan law uk-tribunals text {id}"),
    ("UK judgment", r"\[\d{4}\] (?:UKSC|UKPC|UKFTT|UKUT|EWCA|EWHC|EWCOP|EWFC)\b[\w ()]*", "[2019] UKSC 5", "AGENT", "https://caselaw.nationalarchives.gov.uk/"),
    # a page of the United States Reports, the only report whose cases an official source finds by citation
    ("US Supreme Court", rf"{us_scotus.CITATION}(?: \(\d{{4}}\))?", "576 U.S. 644", "TOOL", 'fazan law us-courts text "{id}"'),
    ("US federal court", r"USCOURTS-[A-Z]+\d*-[\w-]+|(?:ca\d{1,2}|cadc|\d{1,2}(?:st|nd|rd|th) Cir\.|(?:D\.C\.|Fed\.) Cir\.),? (?:No\. ?)?\d\d-\d{1,5}|(?:[NSEWMC]\. ?)?D\. ?[A-Z][A-Z.' ]*\d{1,2}:\d\d-[A-Z]{2}-\d{1,6}", "N.D. CAL. 5:22-CV-08861", "TOOL", 'fazan law us-courts text "{id}"'),
    ("ECLI", nl_courts.ECLI, "ECLI:NL:RVS:2022:93", "TOOL", "fazan law nl-courts text {id}"),
    # series that only US reports have. The United States Reports have an official source of their own; "10 F. 5" or "3 Wash. 7" could be something else.
    ("US case", r"\d{1,4} (?:(?:P|A|N\. ?E|N\. ?W|S\. ?E|S\. ?W|F|N\. ?Y)\. ?[23]d|(?:So|Cal|Ill|Wis|Wash|F\. ?Supp|Cal\. ?App|Ill\. ?App|Ohio St)\. ?[23]d|Cal\. ?(?:App\. ?)?4th|N\. ?Y\.|Cal\.) \d{1,5}", "443 P.2d 131", "TOOL", 'fazan law us-cases text "{id}"'),
    ("ECLI", r"ECLI:ES:TC:\d{4}:\w+", "ECLI:ES:TC:2013:17", "TOOL", "fazan law es tc text {id}"),
    ("ECLI", r"ECLI:ES:[A-Z]+:\d{4}:\w+", "ECLI:ES:TS:2013:1916", "AGENT", "https://www.poderjudicial.es/search/"),
    ("ECLI", de_courts.ECLI, "ECLI:DE:BFH:2020:U.120220.IR5.18.0", "TOOL", "fazan law de-courts text {id}"),
    # file numbers that only the German federal courts have; those of the Federal Administrative Court look like any administrative court's
    ("German federal court", r"(?:[IVX]+[A-Z]? Z[RBA]|[1-6] StR|[12] Bv[A-Z]|[1-9]\d? A(?:ZR|ZB|BR|ZN)|B \d+ [A-Z]{1,3}|\d+ (?:W|Ni) \((?:pat|EP)\)) \d+/\d\d(?: \(EP\)| [A-Z]{1,2})?", "VIII ZR 220/10", "TOOL", 'fazan law de-courts text "{id}"'),
    ("ECLI", r"ECLI:AT:[A-Z0-9]+:\d{4}:[A-Z0-9.]+", "ECLI:AT:OGH0002:2022:0100OB00023.21M.0329.000", "TOOL", "fazan law at-courts text {id}"),
    # the supreme courts and the federal administrative court of Austria
    ("Austrian court", r"\d{1,2} ?O[BS](?:A|S)? ?\d{1,5}/\d\d ?[a-z]?|R[ao] ?\d{4}/\d\d/\d{4}|[GILW]\d{3} \d{7}-\d+(?:/\d+[EZ])?", "W101 2345895-1", "TOOL", 'fazan law at-courts text "{id}"'),
    ("ECLI", fr_courts.ECLI, "ECLI:FR:CECHR:2025:467982.20251024", "TOOL", "fazan law fr-courts text {id}"),
    ("ECLI", fr_judicial.ECLI, "ECLI:FR:CCASS:2020:C300123", "TOOL", "fazan law fr-judicial text {id}"),
    ("Cour de cassation (France)", fr_judicial.APPEAL, "19-23.456", "TOOL", "fazan law fr-judicial text {id}"),
    ("French appeal court", fr_courts.APPEAL_NUMBER, "22PA01234", "TOOL", "fazan law fr-courts text {id}"),
    ("Conseil constitutionnel", rf"{const_courts.FR_NUMBER}|{const_courts.FR_ECLI}", "2023-849 DC", "TOOL", 'fazan law const-courts text fr "{id}"'),
    ("ECLI", const_courts.IT_ECLI, "ECLI:IT:COST:2020:1", "TOOL", "fazan law const-courts text it {id}"),
    ("ECLI", const_courts.CZ_ECLI, "ECLI:CZ:US:2011:PL.US.24.10.1", "TOOL", "fazan law const-courts text cz {id}"),
    ("Czech Constitutional Court", const_courts.CZ_NUMBER, "PL. ÚS 24/10", "TOOL", 'fazan law const-courts text cz "{id}"'),
    ("Swedish court", se_courts.SE_REPORT, "NJA 2020 S. 397", "TOOL", 'fazan law courts text se "{id}"'),
    ("Hong Kong judgment", hk_courts.HK_CITATION, "[2024] HKCFA 1", "TOOL", 'fazan law courts text hk "{id}"'),
    ("ECLI", cz_courts.CZ_ECLI, "ECLI:CZ:NS:2005:25.CDO.1017.2004.1", "TOOL", "fazan law courts text cz {id}"),
    ("Czech Supreme Court", r"\d{1,2} (?:[CTO]DO|ICDO|NS[CČ][RŘ]) \d{1,5}/(?:19|20)\d\d", "25 CDO 1017/2004", "TOOL", 'fazan law courts text cz "{id}"'),
    ("ECLI", cz_courts.NSS_ECLI, "ECLI:CZ:NSS:2016:5.AS.194.2014.45", "TOOL", "fazan law courts text cz-admin {id}"),
    ("Czech Supreme Administrative Court", r"\d{1,2} A(?:S|DS|FS|ZS) \d{1,4}/20\d\d(?: ?- ?\d{1,4})?", "5 AS 194/2014 - 45", "TOOL", 'fazan law courts text cz-admin "{id}"'),
    ("ECLI", be_courts.BE_ECLI, "ECLI:BE:CASS:2020:ARR.20200109.1N.1", "TOOL", "fazan law courts text be {id}"),
    ("domain name dispute at WIPO", wipo_panels.WIPO_NUMBER, "D2000-0003", "TOOL", "fazan law courts text wipo {id}"),
    ("Supreme Court of Japan", jp_courts.JP_NUMBER, "平成24(受)2280", "TOOL", 'fazan law courts text jp "{id}"'),
    ("New York decision", us_ny_courts.NY_NUMBER, "2020 NY SLIP OP 00999", "TOOL", 'fazan law courts text us-ny "{id}"'),
    ("Irish judgment", ie_courts.IE_CITATION, "[2021] IESC 12", "TOOL", 'fazan law courts text ie "{id}"'),
    ("Illinois decision", us_state_courts.IL_NUMBER, "2019 IL APP (1ST) 181594", "TOOL", 'fazan law courts text us-il "{id}"'),
    ("South Dakota decision", us_state_courts.SD_NUMBER, "2009 S.D. 41", "TOOL", 'fazan law courts text us-sd "{id}"'),
    ("Maine decision", us_state_courts.ME_NUMBER, "2024 ME 10", "TOOL", 'fazan law courts text us-me "{id}"'),
    ("US immigration appeals", us_bia.BIA_NUMBER, "27 I&N DEC. 825", "TOOL", 'fazan law courts text us-bia "{id}"'),
    ("EFTA Court", efta_court.CASE, "E-1/20", "TOOL", 'fazan law efta-court text "{id}"'),
    ("EBA question", eba_qa.NUMBER, "2018_4233", "TOOL", "fazan law eba-qa text {id}"),
    # the terms of the site keep out programs that gather its data: one decision, in a browser
    ("EPO board of appeal", r"[DGJRTW] \d{1,4}/\d\d", "T 0154/04", "AGENT", "https://www.epo.org/en/case-law-appeals/decisions"),
    # other courts of Portugal number their rulings the same way, so the name of the court has to be there
    ("Portuguese Constitutional Court", rf"(?=.*(?:\bTC\b|TRIBUNAL CONSTITUCIONAL)){const_courts.PT_NUMBER}", "ACÓRDÃO DO TC 268/2023", "TOOL", 'fazan law const-courts text pt "{id}"'),
    ("US public law", rf"{us_docs.LAW}|1\d\d-\d{{1,4}}", "P.L. 116-283", "TOOL", 'fazan law us-docs text "{id}"'),
    ("US Statutes at Large", us_docs.STATUTE, "78 STAT. 241", "TOOL", 'fazan law us-docs text "{id}"'),
    ("Federal Register", rf"{us_docs.CITATION}|{us_docs.ORDER}", "89 FR 32842", "TOOL", 'fazan law us-docs text "{id}"'),
    ("Federal Register", r"(?:[A-Z]\d{0,2}-)?20\d\d-\d{5}", "2024-08038", "TOOL", "fazan law us-docs text {id}"),
    ("ECLI", r"ECLI:[A-Z]{2}:[A-Z0-9.]+:\d{4}:[A-Z0-9.]+", "ECLI:SI:VSRS:2020:II.IPS.1.2020", "PERSON", "https://e-justice.europa.eu/ecli/{id}"),
]


@lru_cache(maxsize=20000)
def _norm(text: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", plain.casefold()).split())


@lru_cache
def registry() -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """(bodies by id, sources)."""
    hand = tomllib.loads((REGISTRY / "sources.toml").read_text(encoding="utf-8"))
    bodies: dict[str, dict[str, Any]] = {}
    with (REGISTRY / "bodies.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            if "id" in row:
                bodies[row["id"]] = {**row, "eu": True}
    for row in hand["body"]:
        bodies[row["id"]] = row
    return bodies, hand["source"]


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def _norm_path(url: str) -> str:
    p = posixpath.normpath(urlsplit(url).path or "/")
    return p if p.startswith("/") else "/" + p


def _path_under(url: str, base_url: str) -> bool:
    u, b = _norm_path(url), _norm_path(base_url).rstrip("/")
    return u == b or u.startswith(b + "/")


def _source_for_url(url: str) -> dict[str, Any] | None:
    host = _host(url)
    found = [s for s in registry()[1] if _host(s["url"]) == host and (not s.get("shared_host") or _path_under(url, s["url"]))]
    return max(found, key=lambda s: len(_norm_path(s["url"])) if _path_under(url, s["url"]) else 0, default=None)


# Anywhere in the address, because an archive writes the address of the page behind its own.
_NEVER_KEPT = re.compile(r"(?:^|/|\.)(?:(?:fred|alfred|geofred|api)\.stlouisfed\.org\.?|research\.stlouisfed\.org\.?/a?l?fred2?)(?![\w.-])", re.I)


def never_kept(url: str) -> str:
    """Why no copy of this address may be made, in a case or in an archive; "" when one may."""
    if not _NEVER_KEPT.search(unquote(url)):
        return ""
    return f"{url} was not saved: the terms of FRED forbid to store, cache or archive anything of it. `fazan stats fred` shows figures; save them from the office that publishes them"


def _is_official(url: str) -> bool:
    """Whether the host belongs to a source or body in the registry. Anything else is a lead, not evidence."""
    host = _host(url)
    bodies, sources = registry()
    homes = {_host(s["url"]) for s in sources} | {_host(b["homepage"]) for b in bodies.values() if b.get("homepage")}
    for s in sources:
        if s.get("official") is False:  # a library's copy that a command of ours reads
            homes -= {_host(s["url"]), *(_host(bodies[b].get("homepage") or "") for b in s["bodies"])}
    return host in homes or host.endswith(".europa.eu") or host.endswith(".gob.es")


def is_national_law(url: str) -> bool:
    """Whether this address belongs to a collection of a country's laws that no command reads with its dates."""
    if re.match(at_courts.ADDRESS, url) or re.search(r"//www\.govinfo\.gov/\S*\b(?:USREPORTS|USCOURTS|usreports|uscourts)\b", url):  # RIS and GovInfo keep decisions of courts beside the laws
        return False
    return bool((_source_for_url(url) or {}).get("law"))


# Places that Fazan has no law of, though a part of their name is the name of one that it has.
_OTHERS = (
    "New South Wales", "New Mexico", "Baja California", "British Virgin Islands", "British Indian Ocean Territory", "American Samoa", "US Virgin Islands",
    "Dutch Caribbean", "Netherlands Antilles", "French Polynesia", "French Guiana", "Spanish Town", "Luxembourg Province", "Province of Luxembourg", "South Georgia", "North Korea",
)
# The countries of the registry whose law no command of ours compares.
_BY_HAND = {"es": "Spain", "it": "Italy", "hu": "Hungary", "ad": "Andorra", "uy": "Uruguay"}


_BESIDE_A_PLACE = frozenset("the of in law laws act acts legislation statutes court courts judgments state canton province region republic kingdom".split())


def _law_of_country(query: str, *, alone: bool = False) -> list[dict[str, Any]]:
    """Where the law of a country named in the query is. The longest name counts: Northern Ireland is not Ireland, New Mexico not Mexico.

    alone: only when the query asks for nothing but the place, as "the Netherlands" or "courts of Germany"."""
    bodies, sources = registry()
    asked = f" {_norm(query)} "
    named = [(_norm(n), b) for b in dict.fromkeys(b for s in sources if s.get("law") or s["id"] == "es/boe" for b in s["bodies"]) for n in bodies[b]["names"]]
    found: dict[str, None] = {}
    for name in sorted({n for n, _ in named} | set(map(_norm, _OTHERS)), key=len, reverse=True):
        if name and f" {name} " in asked:
            asked = asked.replace(f" {name} ", " | ")
            found |= dict.fromkeys(b for n, b in named if n == name)
    return [] if alone and set(asked.split()) - _BESIDE_A_PLACE - {"|"} else [bodies[b] for b in found]


def place_code(name: str) -> str:
    """The code of a country, state or region under any of the names that the registry knows, "" when it is none of ours."""
    codes = {_place(s) for b in _find_body(name) for s in registry()[1] if b["id"] in s["bodies"] and s.get("law")}
    return next(iter(codes)) if len(codes) == 1 and codes <= set(PLACES) else ""


def _place(s: dict[str, Any]) -> str:
    """Whose source this is: the code of a country, or of a state or region that has laws of its own here."""
    named = re.match(r"fazan search --(?:in )?([\w-]+)", s.get("command", ""))
    if named and named[1] in PLACES:
        return named[1]
    country, _, rest = s["id"].partition("/")
    region = f"{country}-{rest.partition('-')[0]}"
    return region if region in PLACES else country


def _reference(code: str, s: dict[str, Any]) -> str:
    """The reference of the skill that tells the traps of a place, or of one of its sources that has another one."""
    file = "us-states" if code in STATES else REGIONS[code].module.replace("_", "-") if code in REGIONS else {"es": "spain", "hu": "", "ad": "", "uy": ""}.get(code, code)
    for part, other in (("trademark", "trademarks"), ("us-cases", "us-cases"), ("us-data", "us-data")):
        file = other if part in s.get("command", "") else file
    return f"references/{file}.md of the skill fazan-legal-sources" if file else ""


def _with_place(body: dict[str, Any], own: list[dict[str, Any]], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """For a country, state or region: the answer to every question an agent has on it, in one look. The rows of its law get an example and the reference to
    read, and its courts and registers follow."""
    code = next((_place(s) for s in own if s.get("law") or s["id"] == "es/boe"), "")
    if not code or (PLACES[code].name if code in PLACES else _BY_HAND.get(code)) not in body["names"]:
        return rows
    for s, row in zip(own, rows):
        if code in PLACES and s.get("command", "").endswith(("fazan compare <number> <article>", "fazan compare <number> <section>")):
            law = "us/usc/29/207" if s["id"] == "us/usc" else f"{PLACES[code].example} --article {shlex.quote(PLACES[code].article)}"
            row["example"] = f"fazan law {code} text {law} --as-of YYYY-MM-DD"
    more = [s for s in registry()[1] if s not in own and s.get("command") and _place(s) == code and not s["command"].startswith(("fazan stats", "fazan coi"))]
    told = ""
    rows = [*rows, *map(_source_row, more)]
    for s, row in zip([*own, *more], rows):
        if (read := _reference(code, s)) and read != told:
            row["read_first"] = told = read
    if inside := [p for p in PLACES if p.startswith(f"{code}-")]:
        rows[0]["states_and_regions"] = f"with a law of their own here: {', '.join(inside)}. No other one is covered"
    return rows


def _source_row(s: dict[str, Any]) -> dict[str, Any]:
    if s.get("command"):
        kind, action = "TOOL", s["command"]
    elif s["automation"] == "person_only":
        kind, action = "AGENT" if s.get("routes") else "PERSON", s["url"]
    else:
        kind, action = "GENERIC", f"fazan sources get {s['url']}"
    row = {"answer": kind, "use": action, "source": s["id"], "holds": s["holds"], "checked": str(s["checked"])}
    for key in ("reason", "routes"):
        if s.get(key):
            row[key] = s[key]
    return row


def _find_body(query: str) -> list[dict[str, Any]]:
    bodies, _ = registry()
    if query.upper() in bodies:
        return [bodies[query.upper()]]
    q = _norm(query)
    exact = [b for b in bodies.values() if q in (_norm(b["id"]), *map(_norm, b["names"]))]
    current = [b for b in exact if not b.get("ended")]
    if exact:
        return current or exact
    if place := _law_of_country(query, alone=True):
        return place
    words = set(q.split())
    loose = [b for b in bodies.values() if not b.get("ended") and words and any(words <= set(_norm(n).split()) for n in b["names"])]
    return sorted(loose, key=lambda b: (not b.get("homepage"), len(b["names"][0])))


def _by_title(query: str) -> dict[str, Any] | None:
    """An act named the way people cite it: Regulation (EU) 2022/2065, Directiva 2011/83/UE, Real Decreto 1007/2023."""
    m = re.search(r"\b(regulation|reglamento|directive|directiva)\b.*?\b(\d{1,4})/(\d{1,4})\b", query, re.I)
    if m:
        letter = "L" if m[1].lower().startswith("directiv") else "R"
        first, second = int(m[2]), int(m[3])
        # Regulations before 2015 are number/year; everything else is year/number.
        year, number = (second, first) if letter == "R" and (re.search(r"\bn[.oº]*\s*\d", query, re.I) or first < 1950) and second > 1950 else (first, second)
        if letter == "R" and re.search(r"\((?:EC|EEC|CE|CEE|Euratom)\)", query, re.I):  # always number/year
            year, number = second, first
        year += 1900 if 50 <= year < 100 else 0
        if 1950 <= year <= 2100:
            return {"answer": "TOOL", "scheme": "CELEX", "use": f'fazan law eu text "3{year}{letter}{number:04d}"', "note": "number derived from the name: check the title"}
    m = re.search(r"\b(ley org[aá]nica|ley|real decreto[- ]ley|real decreto legislativo|real decreto|orden)\b.*?\b(\d+/\d{4})\b", query, re.I)
    if m:
        return {"answer": "TOOL", "scheme": "title", "use": f'fazan law boe search "{m[1].lower()} {m[2]}"'}
    if re.search(r"\b(?:Act|Regulations|Order|Rules|Measure)\b.*\b(?:1[2-9]|20)\d\d$", query.strip()) and not re.search(r"\bof (?:1|2)\d{3}$", query.strip()):
        return {"answer": "TOOL", "scheme": "title", "use": f'fazan search --uk "{query.strip()}"'}
    m = re.fullmatch(r"C?ETS\s*(?:no\.?\s*)?(\d{1,3})", query.strip(), re.I)
    if m:
        return {
            "answer": "GENERIC",
            "scheme": "CETS",
            "use": f"fazan sources get https://www.coe.int/en/web/conventions/full-list?module=treaty-detail&treatynum={int(m[1])}",
            "note": "Council of Europe Treaty Office; for Spain's ratification text also search BOE",
        }
    m = re.search(r"\b(?:protocol|protocolo)\s*(?:no\.?|n[úu]m\.?|n\.?[ºo]?)?\s*(\d{1,2})\b", query, re.I)
    if m and (re.search(r"\b(?:echr|cedh|european convention|convenio europeo|coe|council of europe)\b", query, re.I) or m[0] == query.strip()) and not re.search(r"\b(?:optional|facultativo|covenant|pacto)\b", query, re.I):
        return {
            "answer": "AGENT",
            "scheme": "title",
            "use": f'web search: site:boe.es "Protocolo" "{m[1]}" Convenio Derechos Humanos ratificación; then law boe text <its BOE-A number>',
            "also": f'fazan law hudoc search "Protocol No. {m[1]}" --lang ALL',
            "note": "ECHR protocol: BOE published Spain's ratification instrument, but `fazan law boe search` covers consolidated laws only; `fazan law boe meta BOE-A-1999-10148 --analysis` lists those that changed the Convention since 1999; CoE Treaty Office (rm.coe.int) holds the authentic English/French text",
        }
    return None


def find(query: str) -> list[dict[str, Any]]:
    if (code := query.strip().lower()) in PLACES:  # "us-tx", as other commands take it
        query = PLACES[code].name
    query = query.strip()
    if named := recognise(query):
        # A number of a UK act can name a section and a day too, and the command reads both.
        number = query.rpartition("legislation.gov.uk/")[2].removeprefix("id/") if named.source == "uk" else f'"{named.id}"' if named.source == "eu" else shlex.quote(query if named.provision else named.id)
        return [{"answer": "TOOL", "scheme": {"boe": "BOE", "eu": "CELEX", "uk": "legislation.gov.uk"}.get(named.source, named.jurisdiction), "use": f"fazan law {named.source} text {number}"}]
    if EU_IN_BOE.fullmatch(query):
        return [{"answer": "TOOL", "scheme": "CELEX", "use": "fazan search --eu WORDS", "note": f"{query.upper()} {EU_NUMBER}"}]
    for scheme, pattern, _, answer, use in IDENTIFIERS:
        if re.fullmatch(pattern, query, re.I):
            return [{"answer": answer, "scheme": scheme, "use": use.format(id=query if scheme == "US case" else query.upper())}]  # "P.2D" is no abbreviation
    if re.match(r"https?://", query):
        for pattern, use in (
            (rf"boe\.es/.*\b({BOE})", "fazan law boe text {}"),
            (r"eur-lex\.europa\.eu/.*CELEX:([0-9A-Z()-]+)", 'fazan law eu text "{}"'),
            (r"hudoc\.echr\.coe\.int/.*\b(00\d-\d+)", "fazan law hudoc text {}"),
            (rf"//(?:docs\.un|undocs)\.org/(?:[a-z]{{2}}/)?({UN_SYMBOL})", 'fazan law un text "{}"'),
            (r"//juris\.ohchr\.org/(?:\w+/)?casedetails/(\d+)", "fazan law un text {}"),
            (r"^(https://www\.aepd\.es/\S+\.pdf)$", 'fazan law es aepd text "{}"'),
            (rf"^https?://(?:www\.)?gov\.uk({uk_tribunals.ADDRESS})", "fazan law uk-tribunals text {}"),
            (de_courts.ADDRESS, "fazan law de-courts text {}"),
            (rf"^{at_courts.ADDRESS}", "fazan law at-courts text {}"),
            (fr_courts.ADDRESS, "fazan law fr-courts text {}"),
            (fr_judicial.ADDRESS, "fazan law fr-judicial text {}"),
            (nl_courts.ADDRESS, "fazan law nl-courts text {}"),
            (const_courts.FR_ADDRESS, "fazan law const-courts text fr {}"),
            (const_courts.IT_ADDRESS, 'fazan law const-courts text it "{}"'),
            (const_courts.CZ_ADDRESS, "fazan law const-courts text cz {}"),
            (hk_courts.HK_ADDRESS, "fazan law courts text hk DIS={}"),
            (ee_courts.EE_ADDRESS, "fazan law courts text ee {}"),
            (be_courts.BE_ADDRESS, "fazan law courts text be {}"),
            (wipo_panels.WIPO_ADDRESS, "fazan law courts text wipo {}"),
            (jp_courts.JP_ADDRESS, "fazan law courts text jp {}"),
            (ie_courts.IE_ADDRESS, "fazan law courts text ie https://judgments.courts.ie/judgments/{}"),
            (us_ny_courts.NY_ADDRESS, "fazan law courts text us-ny {}"),
            (us_state_courts.ME_ADDRESS, "fazan law courts text us-me https://www.courts.maine.gov/courts/sjc/lawcourt/{}.pdf"),
            (us_state_courts.WA_ADDRESS, "fazan law courts text us-wa https://www.courts.wa.gov/opinions/pdf/{}.pdf"),
            (cz_courts.CZ_ADDRESS, "fazan law courts text cz {}"),
            (cz_courts.NSS_ADDRESS, "fazan law courts text cz-admin ID={}"),
            (efta_court.ADDRESS, "fazan law efta-court text https://eftacourt.int/cases/{}"),
            (eba_qa.ADDRESS, "fazan law eba-qa text {}"),
            (icj.ADDRESS, "fazan law icj list {}"),
            (r"//www\.icj-cij\.org/sites/default/files/case-related/(\d+)/", "fazan law icj list {}"),
            (const_courts.PT_ADDRESS, "fazan law const-courts text pt {}"),
            (rf"^({us_docs.ADDRESS})$", 'fazan law us-docs text "{}"'),
            (us_cases.ADDRESS, "fazan law us-cases text {}"),
            (r"//www\.govinfo\.gov/(link/usreports/\d+/\d+|\S*?\bUSREPORTS-\d+-\d+(?:-\d+)?\b)", "fazan law us-courts text {}"),
            (r"//www\.govinfo\.gov/\S*\b(USCOURTS-[A-Za-z]+\d*-[\w-]+)", "fazan law us-courts text {}"),
            (rf"^{us_scotus.FILE}$", "fazan law us-courts text {}"),
            (r"//(?:www\.)?ecoi\.net/(?:.*/)?(?:document|dokument|doc|local)/(\d+)\b", "fazan coi ecoi text {}"),
        ):
            m = re.search(pattern, unquote(query), re.I)
            if m:
                return [{"answer": "TOOL", "use": use.format(m[1])}]
        s = _source_for_url(query)
        if s and s["automation"] == "person_only":
            return [_source_row(s) if s.get("command") else {**_source_row(s), "use": query}]
        return [{"answer": "GENERIC", "use": f"fazan sources get {query}", "official": _is_official(query)}]

    matches = _find_body(query)
    if not matches and (named := _by_title(query)):
        return [named]
    matches = matches or _law_of_country(query)
    if not matches:
        return [{"answer": "UNKNOWN", "query": query, "note": "not in the registry; this does not prove that the body does not exist. For the law of a country, state or region, ask with its name in English; `fazan search --in list` prints all that Fazan can compare"}]
    if len(matches) > 1:
        return [{"answer": "AMBIGUOUS", "candidates": [{"id": b["id"], "name": b["names"][0]} for b in matches[:15]], "total": len(matches)}]
    body = matches[0]
    rows = [_source_row(s) for s in registry()[1] if body["id"] in s["bodies"]]
    own = [s for s in registry()[1] if body["id"] in s["bodies"]]
    if body.get("eu") and all(s.get("cellar", True) for s in own):
        rows.append({"answer": "TOOL", "use": f"fazan law eu search --author {body['id']}", "holds": "documents this body published through the EU Publications Office; completeness not known"})
    if not rows:
        rows.append({"answer": "NO_TOOL", "use": body.get("homepage")})
    rows = _with_place(body, own, rows)
    about = {"body": body["id"], "name": body["names"][0]}
    if body.get("eu") and body["names"][0].startswith("Delegation to "):
        about["note"] = "an office of the EU, and not the law of this country, for which Fazan has no entry. That does not say that no official source exists: look for one on the web"
    if body.get("replaced_by"):
        about["replaced_by"] = body["replaced_by"]
    older = [b["id"] for b in registry()[0].values() if body["id"] in (b.get("replaced_by") or [])]
    if older:
        about["older_documents_under"] = older
    return [{**(about if not n or not r.get("source") or r["source"] in {s["id"] for s in own} else {}), **r} for n, r in enumerate(rows)]


def find_law(country: str, words: str) -> list[dict[str, Any]]:
    """Leads to laws of a country, then the place of its official texts. A country without a dataset gets only the latter."""
    place = find(country)
    s = next((s for s in registry()[1] if s.get("legalize") and s["id"] == place[0].get("source")), None)
    if not s:
        return place
    laws, total = legalize.search(s["legalize"], words)
    if not laws:
        return [{"answer": "UNKNOWN", "query": words, "note": "no title or number in the open dataset has all these words; this does not prove that there is no such law. Ask with fewer words, in the language of the law, or with its abbreviation"}, *place]
    rows = []
    for law in laws:
        address = law["address"]
        if not is_national_law(address):  # the dataset names no address, or one that we do not know as official
            address = s["url"]
        note = "a lead from an open dataset, which is not evidence: read and save the official text"
        if changes := law.get("changes"):
            note += f". The dataset lists changes on {', '.join(changes)}, and maybe earlier ones: check them in the official text, days and acts can be wrong or missing"
        elif "changes" in law:
            note += ". The dataset lists no change, which does not prove that there was none"
        named = recognise(address) if s.get("command") else None
        use = f"fazan law {named.source} text {named.id}" if named else ("" if s["automation"] == "person_only" else "fazan sources get ") + shlex.quote(address)
        rows.append({"answer": "LEAD", "title": law["title"], "number": law["number"], "use": use, "note": note})
    if total > len(laws):
        rows.append({"answer": "MORE", "note": f"{total - len(laws)} more with these words: ask with more words, or with the number of the law"})
    return [*rows, {"dataset": f"https://github.com/legalize-dev/legalize-{s['legalize']} (the licence of its data is in LICENSE)", **place[0]}]


def cmd_find(a: argparse.Namespace) -> None:
    rows = find_law(a.query, a.law) if a.law else find(a.query)
    for r in rows:
        print(json.dumps(r, ensure_ascii=False))
    if rows[0]["answer"] in ("UNKNOWN", "AMBIGUOUS"):
        raise SystemExit(EXIT_NOT_FOUND)


# ---------------- checked download ----------------


def _robots_allow(url: str, *, foreign: bool = False) -> bool:
    parts = urlsplit(url)
    try:
        status, body, _, _ = cached_get(f"{parts.scheme}://{parts.netloc}/robots.txt", ttl_s=86400, retries=0, timeout=20.0, tool=TOOL, **({"foreign": True, "largest": 1_000_000} if foreign else {}))
    except SystemExit:
        return True  # no readable rules; the document request decides
    if status != 200:
        return True
    rules = robotparser.RobotFileParser()
    rules.parse(body.decode("utf-8", "replace").splitlines())
    return rules.can_fetch(USER_AGENT, url)


class Refused(SystemExit):
    """We may not read this address. A browser may not go around that."""


def _refuse(message: str) -> None:
    info(f"ERROR: {message}", tool=TOOL)
    raise Refused(EXIT_UPSTREAM)


_FILE = re.compile(r"\.(?:pdf|docx?|odt|xlsx?|ods|csv|zip|json|xml|txt)$", re.I)


def cmd_get(a: argparse.Namespace) -> None:
    url = a.url
    if urlsplit(url).scheme not in ("http", "https") or not _host(url):
        die(f"{url!r} is not a web address", EXIT_USAGE, tool=TOOL)
    if why := never_kept(url):
        die(why, EXIT_UPSTREAM, tool=TOOL)
    better = find(url)[0]
    if better["answer"] == "TOOL":
        info(f"WARNING: `{better['use']}` reads this document with its identity and dates; a plain copy has neither", tool=TOOL)
    s = _source_for_url(url)
    if s and s["automation"] == "person_only":
        die(f"{s['id']}: {s['reason']}. " + (f"Use {' or '.join(s['routes'])}, then `fazan sources add`" if s.get("routes") else f"Ask the user how to open {url}"), EXIT_UPSTREAM, tool=TOOL)
    if not _robots_allow(url):
        die(f"{_host(url)} asks programs not to read this address (robots.txt). Ask the user to open {url}", EXIT_UPSTREAM, tool=TOOL)

    cellar = re.match(r"https?://publications\.europa\.eu/resource/cellar/[\w.-]+$", url)
    try:
        if s and s["automation"] == "browser" and not _FILE.search(urlsplit(url).path):
            raise SystemExit(EXIT_UPSTREAM)  # known to answer programs with an empty page; its files can come all the same, and a browser gives no text of them
        _get_direct(a, url, s, bool(cellar))
        return
    except Refused:
        raise
    except SystemExit as exc:
        if exc.code != EXIT_UPSTREAM or cellar:
            raise
    if not rate_limit(urlsplit(url).hostname or "default", 1.0, max_wait_s=5.0):
        raise SystemExit(EXIT_UPSTREAM)  # the site asked us to wait: a browser may not go around that
    info("the plain download does not give this page; opening the page in a headless browser", tool=TOOL)
    page, final_url = _headless(url)
    if page is None:
        die(f"{final_url}. {NEXT_ROUTES.format(url=url)}", EXIT_UPSTREAM, tool=TOOL)
    if final_url != url:
        s = _check_destination(url, final_url)
    _store(a, url, s, page, "text/html", final_url, now_iso(), {"via": "headless-browser"})


def _check_destination(url: str, final_url: str) -> dict[str, Any] | None:
    """The registry entry of the address a site sends us on to. Ends the run if we may not read it."""
    if _host(final_url) != _host(url):
        info(f"the site sent us on to {final_url}", tool=TOOL)
    if why := never_kept(final_url):
        _refuse(why)
    s = _source_for_url(final_url)
    if re.search(r"/(?:error|not-?found|404)(?:\.\w+)?/?$", urlsplit(final_url).path, re.I) and _norm_path(final_url) != _norm_path(url):
        die(f"the site answered with its error page, {final_url}: check the address", EXIT_NOT_FOUND, tool=TOOL)
    if s and s["automation"] == "person_only":
        _refuse(
            f"{s['id']}: {s['reason']} (redirected to {final_url}). "
            + (f"Use {' or '.join(s['routes'])}, then `fazan sources add`" if s.get("routes") else f"Ask the user how to open {final_url}")
        )
    if not _robots_allow(final_url):
        _refuse(f"{_host(final_url)} asks programs not to read this address (robots.txt, redirected to {final_url}). Ask the user to open {final_url}")
    return s


def _get_direct(a: argparse.Namespace, url: str, s: dict[str, Any] | None, cellar: bool) -> None:
    # CELLAR serves only the exact format it holds, so ask for each in turn; other sites choose themselves.
    wanted = sorted(eu.CELLAR_FORMATS, key=lambda f: "pdf" not in f) if cellar else [""]

    def on_redirect(place: str) -> None:
        _check_destination(url, place)

    for accept in wanted:
        headers = {"Accept": accept, "Accept-Language": a.lang.lower()} if cellar else {}
        status, body, answer, final_url = cached_get(url, headers=headers, timeout=120.0, min_interval_s=1.0, on_redirect=on_redirect, tool=TOOL)
        if status == 300 and body and (chosen := eu._pick_300_manifestation(body, final_url)):
            _check_destination(url, chosen)
            status, body, answer, final_url = cached_get(chosen, headers={"Accept": accept}, timeout=120.0, min_interval_s=1.0, on_redirect=on_redirect, tool=TOOL)
        if status == 200 and body.strip():
            break
    if final_url != url:
        s = _check_destination(url, final_url)
    if status in (404, 410):
        die(f"not found (HTTP {status}): {url}", EXIT_NOT_FOUND, tool=TOOL)
    if status != 200 or not body.strip():
        die(f"HTTP {status} or an empty answer for {url}", EXIT_UPSTREAM, tool=TOOL)
    _store(a, url, s, body, answer.get("content-type", ""), final_url, answer[RETRIEVED_AT], {})


def _store(
    a: argparse.Namespace, url: str, s: dict[str, Any] | None, body: bytes, content_type: str, final_url: str, retrieved_at: str, how: dict[str, Any]
) -> None:
    """Save the document and its readable text, if it holds the words of --expect."""
    official = _is_official(final_url)
    if not official:
        info(f"WARNING: {_host(final_url)} is not in the registry: a lead, not official evidence", tool=TOOL)
    kind = content_type.split(";")[0].strip().lower()
    is_pdf = body.lstrip().startswith(b"%PDF")
    ext = ".pdf" if is_pdf else {"text/html": ".html", "application/xhtml+xml": ".html", "application/xml": ".xml", "text/xml": ".xml", "application/json": ".json", "text/csv": ".csv", "text/plain": ".txt"}.get(kind, ".bin")
    parts = urlsplit(url)
    base = safe_filename(f"{_host(url)}{parts.path}" + (f"_{parts.query}" if parts.query else ""))
    base = base.removesuffix(ext)
    base = f"{base}_{hashlib.sha256(url.encode('utf-8')).hexdigest()[:8]}"
    text = ""
    if ext == ".html":
        text, rest = _law.page_text(body)
        if len(text) < 200:
            die(f"{final_url} answered with almost no text", EXIT_UPSTREAM, tool=TOOL)
        text += rest
    sample = body[:3000].decode("utf-8", "replace") if ext == ".txt" else text[:3000]
    if _CHALLENGE.search(sample):
        die(f"{final_url} shows a check for people instead of the document. {NEXT_ROUTES.format(url=url)}", EXIT_UPSTREAM, tool=TOOL)
    words = "" if not a.expect else _law.pdf_text(body) if is_pdf else text or body.decode("utf-8", "replace")
    if is_pdf and a.expect and not words:
        die("no text can be read in this PDF (a scan, or a damaged file), so nothing shows that it is the document: nothing was saved. Save the page as HTML, or read the PDF with OCR first", EXIT_UPSTREAM, tool=TOOL)
    if a.expect and not _holds(a.expect, words):
        die(f"the page opened but does not contain {a.expect!r}: it is not the document, nothing was saved. {NEXT_ROUTES.format(url=url)}", EXIT_UPSTREAM, tool=TOOL)
    common = {"source_url": final_url, "retrieved_at": retrieved_at, "citation_url": url}
    extra = {"official": official, "source": s["id"] if s else None, **how}
    write_artifact(a.out, base + ext, body, kind="page", **common, extra=extra)
    if text:
        md = f"# {url}\n\n- **Citation URL:** {url}\n- **Retrieved:** {retrieved_at}\n- **Official source:** {'yes' if official else 'NO, a lead only'}\n\n---\n\n{text}\n"
        write_artifact(a.out, base + ".md", md, kind="page", **common, source_bytes=body, extra={**extra, "derived_from": base + ext})
    elif is_pdf:
        info(f"read it with: pdf-extract {Path(a.out) / (base + ext)} --out {a.out}", tool=TOOL)


def _holds(expect: str, text: str) -> bool:
    """Whether the words stand in a text. A word that a line end of a PDF cuts may be asked for with a hyphen and without."""
    return any(" ".join(expect.split()).casefold() in " ".join(text.replace(UNSURE, read).split()).casefold() for read in ("", "-"))


def _headless(url: str) -> tuple[bytes | None, str]:
    """(page, final address) after its scripts ran, or (None, why). An ordinary headless browser, nothing disguised."""
    if not shutil.which("agent-browser"):
        return None, "agent-browser is not installed"
    session = f"sources-{os.getpid()}"

    def step(*args: str) -> str:
        run = subprocess.run(["agent-browser", "--session", session, *args], capture_output=True, text=True, timeout=45)
        if run.returncode:
            raise ValueError((run.stderr or run.stdout).strip().splitlines()[0][:200] if (run.stderr or run.stdout).strip() else "no answer")
        return run.stdout

    try:
        step("open", url)
        step("wait", "4000")
        final_url = step("get", "url").strip()
        page = step("get", "html", "html")
        return f"<html>{page}</html>".encode(), final_url
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        return None, f"the headless browser could not open {url}: {exc if isinstance(exc, ValueError) else type(exc).__name__}"
    finally:
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            subprocess.run(["agent-browser", "--session", session, "close"], capture_output=True, timeout=20)


def cmd_add(a: argparse.Namespace) -> None:
    """Store a file that an agent or the user got another way, with its address and route."""
    if urlsplit(a.url).scheme not in ("http", "https") or not _host(a.url):
        die(f"{a.url!r} is not a web address", EXIT_USAGE, tool=TOOL)
    if why := never_kept(a.url):
        die(why, EXIT_UPSTREAM, tool=TOOL)
    if len(a.expect) < 6:
        die("--expect needs words that only the real document has, such as its ECLI or title", EXIT_USAGE, tool=TOOL)
    try:
        body = Path(a.file).read_bytes()
    except OSError as exc:
        die(f"cannot read {a.file}: {exc.strerror}", EXIT_USAGE, tool=TOOL)
    kinds = {".html": "text/html", ".htm": "text/html", ".xml": "application/xml", ".json": "application/json", ".txt": "text/plain", ".md": "text/plain"}
    kind = kinds.get(Path(a.file).suffix.lower(), "text/html" if re.match(rb"\s*<(!doctype html|html)", body[:200], re.I) else "")
    if not kind and not body.lstrip().startswith(b"%PDF"):
        die(f"{a.file} is neither a PDF nor a text or web page", EXIT_USAGE, tool=TOOL)
    if a.via in ("web-archive", "firecrawl") and not a.copied_at:
        die(f"--copied-at is needed for {a.via}: the day the copy was made", EXIT_USAGE, tool=TOOL)
    how = {"via": a.via, "copied_at": _law._iso_date(_law._check_date8(a.copied_at, "--copied-at") or "") if a.copied_at else None}
    _store(a, a.url, _source_for_url(a.url), body, kind, a.url, now_iso(), how)


# ---------------- import of the EU body list ----------------


def cmd_refresh(a: argparse.Namespace) -> None:
    """Import the EU corporate-body table (Publications Office, CC BY 4.0)."""
    prefixes = (
        "PREFIX skos: <http://www.w3.org/2004/02/skos/core#> PREFIX dct: <http://purl.org/dc/terms/> "
        "PREFIX foaf: <http://xmlns.com/foaf/0.1/> PREFIX owl: <http://www.w3.org/2002/07/owl#> "
    )

    def ask(query: str) -> list[dict[str, str]]:
        return eu._cellar_sparql(prefixes + query, ttl_s=86400)[1]

    version = ask(f"SELECT ?v WHERE {{ <{BODY_TABLE}> owl:versionInfo ?v }}")[0]["v"]
    ids = sorted({r["b"].rsplit("/", 1)[1] for r in ask(f"SELECT DISTINCT ?b WHERE {{ ?b skos:inScheme <{BODY_TABLE}> }} LIMIT 10000")})
    homes = {r["b"].rsplit("/", 1)[1]: r["h"] for r in ask(f"SELECT DISTINCT ?b ?h WHERE {{ ?b skos:inScheme <{BODY_TABLE}> ; foaf:homepage ?h }} LIMIT 10000")}
    names: dict[str, dict[str, str]] = {}
    after: dict[str, set[str]] = {}
    ended: set[str] = set()
    for i in range(0, len(ids), 60):  # one query for all names never finishes
        values = " ".join(f"<{BODY_TABLE}/{b}>" for b in ids[i : i + 60])
        rows = ask(
            f"SELECT DISTINCT ?b ?l (LANG(?l) AS ?g) ?r ?d WHERE {{ VALUES ?b {{ {values} }} ?b skos:prefLabel ?l . FILTER(LANG(?l) IN ('en','es')) "
            "OPTIONAL { ?b dct:isReplacedBy ?r } OPTIONAL { ?b owl:deprecated ?d } }"
        )
        for r in rows:
            code = r["b"].rsplit("/", 1)[1]
            names.setdefault(code, {})[r["g"]] = r["l"]
            if r.get("r"):
                after.setdefault(code, set()).add(r["r"].rsplit("/", 1)[1])
            if r.get("d") in ("1", "true"):
                ended.add(code)
    missing = [b for b in ids if b not in names]
    if len(ids) < 1000 or len(missing) > len(ids) // 10:
        die(f"the EU list looks incomplete ({len(ids)} bodies, {len(missing)} without a name); kept the old one", EXIT_UPSTREAM, tool=TOOL)
    lines = [json.dumps({"_": "EU corporate-body table, Publications Office of the EU, CC BY 4.0. Generated by `fazan sources refresh`; do not edit.", "version": version})]
    for b in ids:
        row: dict[str, Any] = {"id": b, "names": list(dict.fromkeys(names.get(b, {}).get(g, b) for g in ("en", "es")))}
        if b in homes:
            row["homepage"] = homes[b]
        if b in after:
            row["replaced_by"] = sorted(after[b])
        if b in ended:
            row["ended"] = True
        lines.append(json.dumps(row, ensure_ascii=False))
    (REGISTRY / "bodies.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"version": version, "bodies": len(ids), "ended": len(ended), "without_name": len(missing)}))


def main() -> None:
    ap = Parser(prog="fazan sources", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("find", help="Which command or address fits an identifier, a URL or a body (EDPS, 32019L0771, Defensor del Pueblo)")
    p.add_argument("query")
    p.add_argument("--law", metavar="WORDS", help="with a country as query: find a law by words of its title in its own language, or by its number (the words go to GitHub's search)")
    p.set_defaults(fn=cmd_find)
    p = sub.add_parser("get", help="Download one public document, with its readable text and a provenance record")
    p.add_argument("url", help="public web address (https://...)")
    p.add_argument("--lang", default="ENG", help="Language for EU Publications Office documents (3 letters)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_get)
    p.add_argument("--expect", help="Words the document must contain, such as its number; otherwise nothing is saved")
    p = sub.add_parser("add", help="Store a file obtained another way, after checking that it is the document")
    p.add_argument("file", help="path to the downloaded file")
    p.add_argument("url", help="The official address of the document")
    p.add_argument("--via", required=True, choices=["shared-browser", "t3-browser", "agent-browser", "web-archive", "firecrawl", "user"], help="How the file was obtained (usually user, shared-browser, or web-archive)")
    p.add_argument("--expect", required=True, help="Words that only the real document has, such as its ECLI")
    p.add_argument("--copied-at", help="web-archive: the day of the copy (YYYY-MM-DD)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_add)
    p = sub.add_parser("refresh", help="Import the current EU list of bodies into the registry")
    p.set_defaults(fn=cmd_refresh)
    a = ap.parse_args()
    run_cli(lambda: a.fn(a))


if __name__ == "__main__":
    main()
