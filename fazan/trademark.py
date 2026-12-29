"""Trademark registers: a search by name (EU, TMview with the offices of the EU countries, Spain, France with WIPO) and one record by its number (the same, and the US).

Registered as `fazan law trademark ...` by fazan/law.py. Each office gives programs its data only with a free key, read from the
environment. The registers of WIPO and the UK are for people: the commands say which page to open, and --open shows it.
Built from the offices' own documents (EUIPO: OpenAPI "Trademark search" 1.1.0 and "TMview Search" 1.0.0; OEPM: WSDL and manual of the
"Localizador de Marcas" service; USPTO: TSDR API guide; INPI: "Utilisation des API PI" 1.0 of 2021).
Tried on 29 December 2026: INPI and USPTO with real keys; EUIPO and TMview only against EUIPO's sandbox, which holds test data
(tests/euipo_sandbox.py); OEPM not yet.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import os
import re
import subprocess
import sys
import unicodedata
import webbrowser
from datetime import date
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlencode

from lxml import etree

from fazan import _law
from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info, parse_json, safe_filename, write_artifact
from fazan._law import pdf_text, save_document
from fazan.es_sources import _row

TOOL = "law"
EU_API = "https://api.euipo.europa.eu/trademark-search/trademarks"
EU_TOKEN = "https://euipo.europa.eu/cas-server-webapp/oidc/accessToken"
TMVIEW_API = "https://api.euipo.europa.eu/tmview-search/trademarks"
EU_WORDS = "wordMarkSpecification.verbalElement"  # the text of a mark, for both services of EUIPO
TMVIEW_ROWS = 50  # the most TMview gives in one answer
# The offices whose marks TMview's service for programs holds. Any other code would find nothing, which must not look like "no such mark".
TMVIEW_FROM = tuple("AT BG BX CY CZ DE DK EE EM ES FI FR GR HR HU IE IT LT LV MT PL PT RO SE SI SK".split())
ES_API = "https://consultas2.oepm.es/WSLocalizador/LDMWS"
ES_NS = "http://webservice.localizador.oepm.es/"
SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
US_API = "https://tsdrapi.uspto.gov/ts/cd/casestatus/{}"
FR_API = "https://api-gateway.inpi.fr"
FR_PARTS = {  # INPI's collections: prefix of its key, register, territory
    "FR": ("FMARK", "French trademark register (INPI)", "France"),
    "EU": ("CTMARK", "EU trademark register (copy at INPI)", "European Union"),
    "WO": ("TMINT", "international trademark register of WIPO (copy at INPI)", "the countries it names"),
}
FR_MAX = 200  # the most INPI gives in one answer
MAX_ROWS = 100  # the most EUIPO gives in one answer
MAX_TERMS = 300  # characters of goods and services per class in a search row; `text` saves all of them
NOT_CHECKED = "Not checked: names that look or sound alike, names used without registration, company names, and every other register"


class Office(NamedTuple):
    register: str
    territory: str
    page: str  # where a person searches
    keys: tuple[str, ...] = ()
    get_key: str = ""


WINDOWS_OPENER = Path("/mnt/c/Windows/explorer.exe")  # under WSL the person's browser is on the Windows side

OFFICES = {
    "eu": Office(
        "EU trademark register (EUIPO)", "European Union", "https://euipo.europa.eu/eSearch/", ("EUIPO_CLIENT_ID", "EUIPO_CLIENT_SECRET"),
        'Register an app at https://dev.euipo.europa.eu and subscribe it to "Trademark search" (free; EUIPO asks for proof of identity and approves each request)',
    ),
    "tmview": Office(
        "TMview, EUIPO's copy of the registers of the EU countries and its own", "the countries each mark names", "https://www.tmdn.org/tmview/", ("EUIPO_CLIENT_ID", "EUIPO_CLIENT_SECRET"),
        'Use the same EUIPO app (https://dev.euipo.europa.eu) and also subscribe it to "TMview Search" (free; EUIPO asks for proof of identity and approves each request)',
    ),
    "es": Office(
        "Spanish trademark register (OEPM)", "Spain", "https://consultas2.oepm.es/LocalizadorWeb/", ("OEPM_USER", "OEPM_PASSWORD"),
        "Ask OEPM for a user name for the web service LOCALIZADOR MARCAS (free): https://www.oepm.es/es/sobre-OEPM/servicios-al-ciudadano/servicios-gratuitos/Servicios-web-de-la-OEPM/acceso-a-servicios-web/",
    ),
    "inpi": Office(
        "French trademark register with INPI's copies of the EU and WIPO registers", "France, EU and the countries a WIPO mark names", "https://data.inpi.fr/", ("INPI_USERNAME", "INPI_PASSWORD"),
        "Make a free account at https://data.inpi.fr, ask there for API access to \"Marques\" (https://data.inpi.fr/espace_personnel/acces), and set the password for which INPI then sends a link: it can differ from that of the account",
    ),
    "us": Office(
        "US trademark register (USPTO)", "United States", "https://tmsearch.uspto.gov/", ("USPTO_API_KEY",),
        "Needs a free TSDR key (with a USPTO.gov account). We have no checked address for the key page (USPTO's old page returns 404): email teas@uspto.gov to ask where to get one. A key from USPTO's Open Data Portal will not work here",
    ),
    "uk": Office("UK trademark register (UK IPO)", "United Kingdom", "https://www.gov.uk/search-for-trademark"),
    "wipo": Office("WIPO Global Brand Database", "the offices it lists", "https://branddb.wipo.int/"),
}
BY_HAND = {
    "uk": "The register's robots.txt keeps all programs out, and no official service for programs was found",
    "wipo": "Its terms of use forbid automated queries, and it shows a human check. INPI has a copy of the international marks, for programs: --office inpi",
}


def _by_hand(office: str) -> str:
    return (
        f"By hand: open {OFFICES[office].page} (--open does this), print the page of the mark to a PDF, then run "
        'fazan sources add FILE.pdf "ADDRESS OF THE PAGE" --via user --expect "NUMBER OF THE MARK"'
    )


def _open(office: str) -> None:
    """Show the office's search page in the person's own browser. Only the page: the search and any human check stay with the person."""
    page = OFFICES[office].page
    if WINDOWS_OPENER.exists():
        try:
            subprocess.Popen([str(WINDOWS_OPENER), page], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            shown = True
        except OSError:  # an agent's sandbox, or WSL without access to Windows programs
            shown = False
    else:
        # Without a screen Python would start a text browser inside this terminal.
        shown = (sys.platform == "darwin" or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))) and webbrowser.open(page)
    info(f"asked your browser to open {page}: search there yourself" if shown else f"no browser could be started here: open {page} yourself", tool=TOOL)


def _keys(office: str) -> list[str]:
    o = OFFICES[office]
    if not o.keys:
        die(f"{o.register}: not read by this tool. {BY_HAND[office]}.\n  {_by_hand(office)}", EXIT_UPSTREAM, tool=TOOL)
    keys = [os.environ.get(k, "").strip() for k in o.keys]
    if not all(keys):
        die(
            f"{o.register}: nothing was looked up. Set {' and '.join(o.keys)}.\n"
            f"  Get a key: {o.get_key}.\n"
            f"  {_by_hand(office)}",
            EXIT_CREDS,
            tool=TOOL,
        )
    # An HTTP library that rejects a header quotes it in its error, so a damaged key must not get that far.
    if not all(k.isprintable() and (office in ("es", "inpi") or k.isascii()) for k in keys):
        die(f"{' or '.join(o.keys)} holds characters that no key has: copy it again", EXIT_CREDS, tool=TOOL)
    return keys


def _failed(office: str, why: str, keys: list[str], code: int = EXIT_UPSTREAM) -> None:
    for key in keys:
        why = why.replace(key, "***")
    die(f"{OFFICES[office].register}: the request failed, so this says nothing about the mark: {' '.join(why.split())[:300]}", code, tool=TOOL)


def _refused(office: str, status: int, keys: list[str]) -> None:
    if status in (401, 403):
        _failed(office, f"HTTP {status}, {' and '.join(OFFICES[office].keys)} not accepted. {OFFICES[office].get_key}", keys, EXIT_CREDS)


def _get(url: str, *, pace: float, **kw: Any) -> tuple[int, bytes, dict[str, str], str]:
    """One request with a key: never cached, and never sent on to another address."""
    return cached_get(url, timeout=90.0, min_interval_s=pace, follow_redirects=False, tool=TOOL, **kw)


def _mark(office: str, **known: Any) -> dict[str, Any]:
    """One record in the shape all registers share. What this register did not give is None and named in not_given."""
    o = OFFICES[office]
    fields = ("mark", "owner", "status", "status_date", "filing_date", "registration_date", "expiry_date")
    row = {"number": known.pop("number"), "office": office, "register": o.register, **{f: known.pop(f, None) or None for f in fields}, "territory": o.territory, **known}
    return {**row, "not_given": [f for f in fields if not row[f]]}


# ---------------- EUIPO ----------------


def _eu_login(office: str, keys: list[str]) -> str:
    """A fresh token of EUIPO, for all its services."""
    basic = base64.b64encode(":".join(keys).encode()).decode()
    headers = {"Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
    status, body, _, _ = _get(EU_TOKEN, pace=1.0, body=urlencode({"grant_type": "client_credentials", "scope": "uid"}).encode(), headers=headers)
    _refused(office, status, keys)
    login = parse_json(body, "EUIPO's login", tool=TOOL) if status == 200 else None
    token = login.get("access_token") if isinstance(login, dict) else None
    if not (isinstance(token, str) and token.isascii() and token.isprintable()):
        _failed(office, f"EUIPO's login gave no token (HTTP {status})", keys)
    return token


def _eu(office: str, token: str, url: str, keys: list[str], *, pace: float = 1.0, **kw: Any) -> tuple[int, Any, bytes, str]:
    """(status, JSON, body, retrieved_at) of one EUIPO address."""
    headers = {"Accept": "application/json", "Authorization": f"Bearer {token}", "X-IBM-Client-Id": keys[0], **kw.pop("headers", {})}
    status, body, got, _ = _get(url, pace=pace, headers=headers, **kw)
    _refused(office, status, keys)
    if status == 200:
        return status, parse_json(body, "EUIPO", tool=TOOL), body, got[RETRIEVED_AT]
    if status != 404:
        _failed(office, f"HTTP {status} {body.decode('utf-8', 'replace')}", [*keys, token])
    return status, None, body, got[RETRIEVED_AT]


def _eu_mark(t: dict[str, Any], classes: list[dict[str, Any]]) -> dict[str, Any]:
    number = t["applicationNumber"]
    return _mark(
        "eu",
        number=number,
        mark=(t.get("wordMarkSpecification") or {}).get("verbalElement"),
        owner="; ".join(p["name"] for p in t.get("applicants") or []),
        status=t["status"],
        status_date=t.get("statusDate"),
        filing_date=t.get("applicationDate"),
        registration_date=t.get("registrationDate"),
        expiry_date=t.get("expiryDate"),
        mark_kind=" ".join(filter(None, (t.get("markBasis"), t.get("markFeature")))),
        designation_date=t.get("designationDate"),  # international registrations: when the EU was named
        classes=classes,
        citation_url=f"https://euipo.europa.eu/eSearch/#details/trademarks/{number}",
    )


def _quoted(value: str) -> str:
    # EUIPO's examples show the asterisk only without quotes, so quotes are used only for the names that need them.
    return value if re.fullmatch(r"[^\"'();,=!~<>\\\s]+", value) else '"' + re.sub(r'(["\\])', r"\\\1", value) + '"'


def _eu_query(name: str, match: str) -> str:
    # The search compares letter by letter: "coca cola" alone finds neither "coca-cola" nor "cocacola". A question mark is any one character.
    parts = [p for p in re.split(r"[\s?-]+", name) if p]
    ways = dict.fromkeys(("?".join(parts), "".join(parts)) if match == "contains" else (name.replace("?", " ").strip(), " ".join(parts), "-".join(parts), "".join(parts)))
    # EUIPO does not say whether capitals matter, and a search that missed "DOG" for "dog" would look like a free name.
    spellings = dict.fromkeys(f(w) for f in (str, str.upper, str.lower, str.title) for w in ways)
    star = "*" if match == "contains" else ""
    return " or ".join(f"{EU_WORDS}=={_quoted(star + s + star)}" for s in spellings)


def _has(name: str, match: str, mark: str | None) -> bool:
    """Whether a mark an office gave has the name, without regard to accents, spaces and signs."""
    return _plain(name) == _plain(mark or "") if match == "exact" else _plain(name) in _plain(mark or "")


def _eu_search(name: str, a: argparse.Namespace, keys: list[str]) -> tuple[int, list[dict[str, Any]]]:
    status, found, body, _ = _eu("eu", _eu_login("eu", keys), EU_API, keys, params={"query": _eu_query(name, a.match), "page": 0, "size": max(10, a.limit)})
    try:
        if status == 404:
            raise KeyError("HTTP 404")
        given = [_eu_mark(t, [{"class": c, "goods_services": None} for c in t["niceClasses"]]) for t in found["trademarks"]]
        rows = [r for r in given if _has(name, a.match, r["mark"])]
        return int(found["totalElements"]) - len(given) + len(rows), rows
    except (KeyError, TypeError, ValueError, AttributeError):
        _failed("eu", f"the answer is not the result list that EUIPO documents: {body.decode('utf-8', 'replace')}", keys)


def _eu_text(number: str, a: argparse.Namespace) -> None:
    number = number.upper().zfill(9) if number.isdigit() else number.upper()
    if not re.fullmatch(r"\d{9}|W\d{8}[A-Z]?", number):
        die(f"{a.number!r} is not a number of the EU register, such as 018000001, or W01000001 for an international registration", EXIT_USAGE, tool=TOOL)
    keys = _keys("eu")
    url = f"{EU_API}/{number}"
    status, t, body, retrieved_at = _eu("eu", _eu_login("eu", keys), url, keys, headers={"Accept-Language": a.lang})
    if status == 404:
        _none("eu", f"no record {number}")
    try:
        if t["applicationNumber"] != number:
            raise ValueError("another number")
        classes = [{"class": g["classNumber"], "goods_services": " | ".join(f"{d['language']}: {'; '.join(d['terms'])}" for d in g["description"])} for g in t["goodsAndServices"]]
        row = _eu_mark(t, classes)
    except (KeyError, TypeError, ValueError, AttributeError):
        _failed("eu", f"the answer is not the record {number} that EUIPO documents: {body.decode('utf-8', 'replace')}", keys)
    _save(a.out, row, ".json", body, url, retrieved_at)


# ---------------- TMview ----------------


def _tmview_mark(t: dict[str, Any], owner: str, territories: list[str], classes: list[dict[str, Any]]) -> dict[str, Any]:
    origin = t["registrationOffice"]
    return _mark(
        "tmview",
        number=t["st13"],
        register=f"copy in TMview (EUIPO) of the register of the office {origin}",
        territory=", ".join(territories) or f"see the register of {origin}",
        mark=(t.get("wordMarkSpecification") or {}).get("verbalElement"),
        owner=owner,
        status=t["status"],
        status_date=t.get("statusDate"),
        filing_date=t.get("applicationDate"),
        registration_date=t.get("registrationDate"),
        expiry_date=t.get("expiryDate"),
        office_of_origin=origin,
        number_at_origin=t["applicationNumber"],
        mark_kind=t.get("markFeature"),
        register_updated=None,
        register_updated_note="TMview does not say when this office last sent its data: the register of the office itself decides",
        classes=classes,
        citation_url=OFFICES["tmview"].page,
    )


def _tmview_query(name: str, match: str) -> str:
    if match == "exact":
        return _eu_query(name, match)
    # With asterisks TMview takes "coca cola" for "coca or cola". So each word is asked for alone, and _has compares the whole name.
    words = re.findall(r"[^\W_]+", name)
    words = [w for w in words if len(w) > 1 or w.isdigit()] or words
    return " and ".join(f"{EU_WORDS}==*{w}*" for w in dict.fromkeys(words))


def _tmview_search(name: str, a: argparse.Namespace, keys: list[str]) -> tuple[int, list[dict[str, Any]]]:
    query = f"({_tmview_query(name, a.match)})"
    if a.origin:
        query = f"registrationOffice=={a.origin} and {query}"
    token, seen, total = _eu_login("tmview", keys), {}, 0
    for page in range(MAX_ROWS // TMVIEW_ROWS):
        # Its answers name a limit of 15, without the time it is for: we take a minute.
        status, found, body, _ = _eu("tmview", token, TMVIEW_API, keys, pace=4.0, params={"query": query, "page": page, "size": TMVIEW_ROWS})
        try:
            if status == 404:
                raise KeyError("HTTP 404")
            total = int(found["totalElements"])
            for t in found["trademarks"]:
                if a.origin and t["registrationOffice"] != a.origin:
                    raise ValueError("a mark of another office")
                owner = "; ".join(p["name"] for p in t.get("applicants") or [] if p.get("name"))
                seen[t["st13"]] = _tmview_mark(t, owner, t.get("territories") or [], [{"class": c, "goods_services": None} for c in t.get("niceClasses") or []])
        except (KeyError, TypeError, ValueError, AttributeError):
            _failed("tmview", f"the answer is not the result list that EUIPO documents: {body.decode('utf-8', 'replace')}", keys)
        if len(seen) >= total or not found["trademarks"]:
            break
    rows = [r for r in seen.values() if _has(name, a.match, r["mark"])]
    # What TMview found and did not send may hold the name too.
    return len(rows) + max(0, total - len(seen)), rows


def _tmview_text(number: str, a: argparse.Namespace) -> None:
    number = re.sub(r"\s", "", number.upper())
    if not re.fullmatch(r"[A-Z]{2}\d{15}", number):
        die(f"{a.number!r} is not a number as TMview writes it: the two letters of the office and 15 digits, such as ES500000001000001. A search shows it", EXIT_USAGE, tool=TOOL)
    keys = _keys("tmview")
    url = f"{TMVIEW_API}/{number}"
    status, t, body, retrieved_at = _eu("tmview", _eu_login("tmview", keys), url, keys, pace=4.0, headers={"Accept-Language": a.lang})
    if status == 404:
        _failed("tmview", f"HTTP 404 for {number}. TMview answers in this way also for some marks that its own search lists: look in the register of the office itself", keys)
    try:
        if t["st13"] != number:
            raise ValueError("another number")
        classes = []
        for c in (c for g in t.get("goodsAndServices") or [] for c in g["classDescriptions"]):
            told = c.get("description") or []
            told = [told] if isinstance(told, dict) else told  # its document shows one, its answers a list
            classes.append({"class": int(n) if (n := str(c["classNumber"])).isdigit() else n, "goods_services": " | ".join(f"{d['language']}: {'; '.join(d.get('terms') or [])}" for d in told)})
        owner = "; ".join(filter(None, (p.get("organizationName") or p.get("name") or p.get("fullName") or " ".join(filter(None, (p.get("firstName"), p.get("lastName")))) for p in t.get("applicants") or [])))
        row = _tmview_mark(t, owner, t.get("territories") or t.get("designatedOffices") or [], classes)
    except (KeyError, TypeError, ValueError, AttributeError):
        _failed("tmview", f"the answer is not the record {number} that EUIPO documents: {body.decode('utf-8', 'replace')}", keys)
    _save(a.out, row, ".json", body, url, retrieved_at)


# ---------------- OEPM ----------------


def _es(operation: str, ask: str, keys: list[str], rows: int) -> tuple[int, list[Any], str]:
    """(number of records found, the records given, retrieved_at) for one question to OEPM's SOAP service."""
    envelope = etree.fromstring(
        f'<e:Envelope xmlns:e="{SOAP}" xmlns:t="{ES_NS}" xmlns:i="http://www.w3.org/2001/XMLSchema-instance"><e:Header><t:identificacion><usuario/><pass/></t:identificacion></e:Header>'
        f"<e:Body><t:{operation}>{ask}<paginado><pagNum>1</pagNum><regsPag>{rows}</regsPag></paginado></t:{operation}></e:Body></e:Envelope>"
    )
    for tag, value in zip(("usuario", "pass"), keys):
        envelope.find(f".//{tag}").text = value
    status, body, got, _ = _get(ES_API, pace=2.0, body=etree.tostring(envelope), headers={"Content-Type": "text/xml; charset=utf-8", "Accept": "text/xml", "SOAPAction": '""'})
    _refused("es", status, keys)
    try:
        root = etree.fromstring(body, etree.XMLParser(resolve_entities=False))
    except etree.XMLSyntaxError:
        root = None
    if root is None:
        _failed("es", f"HTTP {status} without readable XML", keys)
    if fault := root.findtext(".//{*}faultstring"):
        # "Usuario y/o contraseña no validos" is what its manual shows for a wrong login.
        _failed("es", fault, keys, EXIT_CREDS if re.search(r"contrase[ñn]a", fault, re.I) else EXIT_UPSTREAM)
    said, total = root.findtext(".//{*}resultStatus/{*}status"), root.findtext(".//{*}resultStatus/{*}numRegs") or ""
    if status != 200 or said != "OK" or not total.isdigit():
        why = root.findtext(".//{*}descriptionStatus") or ""
        _failed("es", f"HTTP {status}, {said or 'no status'}: {why} (OEPM answers in this way when it finds nothing and also when it fails)", keys)
    return int(total), root.findall(".//{*}signoDistintivoList"), got[RETRIEVED_AT]


def _es_mark(s: Any) -> dict[str, Any]:
    said = lambda path: (s.findtext(path) or "").strip()  # noqa: E731
    letter, bis, link = said("{*}id/{*}modalidad"), said("{*}id/{*}bis"), said("{*}enlaceCEO")
    return _mark(
        "es",
        number=f"{letter}{said('{*}id/{*}numero')}" + (f"-{bis}" if bis else ""),
        mark=said("{*}denominacion"),
        owner=said("{*}primerTitular"),  # the service gives the first owner only
        status=said("{*}situacion"),
        status_date=said("{*}fechaSituacion")[:10],
        mark_kind=" ".join(filter(None, ({"M": "trademark", "N": "trade name", "R": "shop sign", "H": "international registration"}.get(letter), said("{*}tipoMarca")))),
        classes=[{"class": (n.findtext("{*}clase") or "").strip(), "goods_services": (n.findtext("{*}descripcion") or "").strip() or None} for n in s.findall("{*}claseDeNiza")],
        citation_url=link if re.match(r"https?://([\w-]+\.)*oepm\.(es|gob\.es)/", link) else OFFICES["es"].page,
    )


def _es_search(name: str, a: argparse.Namespace, keys: list[str]) -> tuple[int, list[dict[str, Any]]]:
    words = etree.Element("denominacion")
    words.text = name
    how = "CONTENGA" if a.match == "contains" else "CONSISTA_EN"
    ask = (
        "<signoDistintivo><id><modalidad>TODAS</modalidad><numero/><bis/></id>"
        f"<denominacion>{etree.tostring(words, encoding='unicode')}<criterio>{how}</criterio></denominacion><tipoDeSignoDistintivo i:nil=\"true\"/></signoDistintivo>"
    )
    total, found, _ = _es("buscarSignoDistintivo", ask, keys, a.limit)
    return total, [_es_mark(s) for s in found]


def _es_text(number: str, a: argparse.Namespace) -> None:
    m = re.fullmatch(r"([MNRH])[ -]?(\d+)(?:-(\w{1,3}))?", number.upper())
    if not m:
        die(f"{a.number!r} is not a number of the Spanish register: a letter and digits, such as M1000001 (M trademark, N trade name, R shop sign, H international registration)", EXIT_USAGE, tool=TOOL)
    keys = _keys("es")
    total, found, retrieved_at = _es("buscarExpediente", f"<signoDistintivoId><modalidad>{m[1]}</modalidad><numero>{m[2]}</numero><bis>{m[3] or ''}</bis></signoDistintivoId>", keys, 10)
    if not total and not found:
        _none("es", f"no record {number.upper()}")
    rows = [(_es_mark(s), s) for s in found]
    plain = lambda n: re.sub(r"(?<=^[A-Z])0+", "", n)  # noqa: E731
    asked = plain(m[1] + m[2] + (f"-{m[3]}" if m[3] else ""))
    same = [(row, s) for row, s in rows if plain(row["number"]) == asked]
    if len(same) != 1:
        _failed("es", f"asked for {asked}, got {', '.join(row['number'] for row, _ in rows) or 'nothing'}", keys)
    # Only the record itself: the envelope around it holds the time of the answer, which would look like a change in every recheck.
    _save(a.out, same[0][0], ".xml", etree.tostring(same[0][1], encoding="utf-8", with_tail=False), ES_API, retrieved_at)


# ---------------- INPI ----------------


def _inpi(path: str, keys: list[str], *, ask: dict[str, Any] | None = None, accept: str) -> tuple[int, bytes, str, dict[str, str]]:
    """(status, body, retrieved_at, {collection: day INPI last updated it}) of one INPI address, after a login. INPI changes its XSRF cookie with every answer and wants the last one back."""
    cookies: dict[str, str] = {}

    def step(path: str, accept: str, ask: dict[str, Any] | None = None) -> tuple[int, bytes, str]:
        headers = {"Accept": accept, **({"Content-Type": "application/json"} if ask else {})}
        if cookies:
            headers |= {"X-XSRF-TOKEN": cookies.get("XSRF-TOKEN", ""), "Cookie": "; ".join(f"{k}={v}" for k, v in cookies.items())}
        # shortcut: each question logs in again, reuse the login (it lasts 5 minutes) if INPI ever answers 429 too often
        # INPI often answers 522 for some seconds, so it is asked more than the usual three times.
        status, body, got, _ = _get(FR_API + path, pace=2.0, retries=4, headers=headers, body=json.dumps(ask).encode() if ask else None)
        cookies.update(re.findall(r"(?:^|, *)(XSRF-TOKEN|access_token|refresh_token|session_token)=([^;,\s]+)", got.get("set-cookie", "")))
        return status, body, got[RETRIEVED_AT]

    status, *_ = step("/services/uaa/api/authenticate", "application/json")  # answers 401, with the first cookie
    if "XSRF-TOKEN" not in cookies:
        _failed("inpi", f"INPI's login page gave no token (HTTP {status})", keys)
    status, *_ = step("/auth/login", "application/json", {"username": keys[0], "password": keys[1], "rememberMe": True})
    _refused("inpi", status, keys)
    if status != 200 or "access_token" not in cookies:
        _failed("inpi", f"INPI's login gave no token (HTTP {status})", keys)
    if "refresh_token" in cookies:
        cookies.setdefault("session_token", cookies["refresh_token"])  # its manual sends it under this name
    status, body, retrieved_at = step(path, accept, ask)
    if status in (401, 403):
        _failed("inpi", f"HTTP {status} after a login that worked: the account may lack API access to \"Marques\"", [*keys, *cookies.values()], EXIT_CREDS)
    if status not in (200, 404):
        _failed("inpi", f"HTTP {status} {body.decode('utf-8', 'replace')}", [*keys, *cookies.values()])
    # Its licence (2.3) asks for the day of the last update. Without an answer the record says that it is not known.
    told, said, _ = step("/services/apidiffusion/api/marques/metadata", "application/json")
    updated = {}
    try:
        for part, day in json.loads(said)["collectionMetadata"].items() if told == 200 else ():
            updated[part] = date(int(day["year"]), int(day["month"]), int(day["day"])).isoformat()
    except (KeyError, TypeError, ValueError, AttributeError):
        updated = {}
    return status, body, retrieved_at, updated


def _day(value: str) -> str:
    return re.sub(r"^(\d{4})-?(\d\d)-?(\d\d).*$", r"\1-\2-\3", value)


def _inpi_mark(part: str, number: str, updated: dict[str, str], **known: Any) -> dict[str, Any]:
    key, register, territory = FR_PARTS[part]
    known = {"register_updated": updated.get(key), "register_updated_note": "the day INPI gives for the last update of this collection" if key in updated else "INPI did not give the day of the last update", **known}
    return _mark("inpi", number=number, register=register, territory=known.pop("territory", "") or territory, citation_url=f"https://data.inpi.fr/marques/{number}", **known)


def _plain(name: str) -> str:
    """Letters and digits only, without accents: INPI finds words and fragments, and this decides whether a mark has the name."""
    return re.sub(r"[\W_]+", "", "".join(c for c in unicodedata.normalize("NFKD", name.casefold()) if not unicodedata.combining(c)))


def _inpi_search(name: str, a: argparse.Namespace, keys: list[str]) -> tuple[int, list[dict[str, Any]]]:
    if not (wanted := _plain(name)):
        die("the name needs a letter or a digit", EXIT_USAGE, tool=TOOL)
    phrase = re.sub(r'[\[\]"\\]+', " ", name).strip()
    # Without quotation marks INPI looks for ANY of the words. NGram finds the name inside a longer word.
    asked = [f'[Mark_Exp="{s}"]' for s in dict.fromkeys((phrase, phrase.upper(), phrase.lower()))] + ([f"[NGram_Mark={wanted}]"] if a.match == "contains" else [])
    fields = ["ApplicationNumber", "Mark", "ClassNumber", "MarkCurrentStatusCode", "DEPOSANT", "ukey", "ExpiryDate", "DesignatedCountryCode"]
    status, body, _, updated = _inpi("/services/apidiffusion/api/marques/search", keys, ask={"collections": list(FR_PARTS), "query": " OU ".join(asked), "fields": fields, "position": 0, "size": FR_MAX}, accept="application/json")
    try:
        if status == 404:
            raise KeyError("HTTP 404")
        found = json.loads(body)
        count, results, rows = int(found["metadata"]["count"]), found["results"], []
        for r in results:
            said = {f["name"]: [html.unescape(str(v)).strip() for v in f.get("values") or [f.get("value")] if v] for f in r["fields"]}
            one = lambda k: "; ".join(said.get(k, []))  # noqa: E731
            part = next(p for p, (key, *_) in FR_PARTS.items() if one("ukey").startswith(key + "|"))
            number = one("ApplicationNumber")
            if not number:
                raise ValueError("a mark without a number")
            if not _has(name, a.match, one("Mark")):
                continue
            link = re.search(rf"/({part}\w+)$", str((r.get("xml") or {}).get("href", "")))
            rows.append(_inpi_mark(
                part, link[1] if link else part + number.removeprefix(part), updated, mark=one("Mark"), owner=one("DEPOSANT"), status=one("MarkCurrentStatusCode"), expiry_date=_day(one("ExpiryDate")), territory=", ".join(said.get("DesignatedCountryCode", [])),
                classes=[{"class": int(c), "goods_services": None} for c in dict.fromkeys(re.findall(r"\d+", one("ClassNumber"))) if int(c)],
            ))
    except (KeyError, TypeError, ValueError, AttributeError, StopIteration):
        _failed("inpi", f"the answer is not the result list that INPI gives: {body.decode('utf-8', 'replace')}", keys)
    # What INPI found and did not send may hold the name too.
    return len(rows) + max(0, count - len(results)), rows


def _inpi_text(number: str, a: argparse.Namespace) -> None:
    number = re.sub(r"[\s.-]", "", number.upper())
    m = re.fullmatch(r"(FR|EU|WO)(\d+[A-Z]?)", number)
    if not m:
        die(f"{a.number!r} is not a number as INPI writes it: FR, EU or WO and the number, such as WO1000001", EXIT_USAGE, tool=TOOL)
    keys = _keys("inpi")
    path = f"/services/apidiffusion/api/marques/notice/{number}"
    status, body, retrieved_at, updated = _inpi(path, keys, accept="application/xml")
    if status == 404:
        _none("inpi", f"no record {number}")
    try:
        root = etree.fromstring(body, etree.XMLParser(resolve_entities=False))
    except etree.XMLSyntaxError:
        root = None
    said = lambda tag, at=None: (((root if at is None else at).findtext(f".//{{*}}{tag}")) or "").strip()  # noqa: E731
    if root is None or said("ApplicationNumber").removeprefix(m[1]).lstrip("0") != m[2].lstrip("0"):
        _failed("inpi", f"the answer is not the record {number}: {body.decode('utf-8', 'replace')}", keys)

    def names(tag: str) -> str:
        return "; ".join(dict.fromkeys(filter(None, (said("OrganizationName", p) or f"{said('FirstName', p)} {said('LastName', p)}".strip() or " ".join("".join(e.itertext()).strip() for e in p.iterfind(".//{*}FreeFormatNameLine")) for p in root.iterfind(f".//{{*}}{tag}")))))

    # Old French records name the goods once, under a class 00 that does not exist, and the classes after it without goods.
    classes = [{"class": (int(n) or None) if (n := said("ClassNumber", c)).isdigit() else n, "goods_services": " | ".join(" ".join("".join(d.itertext()).split()) for d in c.iterfind(".//{*}GoodsServicesDescription"))} for c in root.iterfind(".//{*}ClassDescription")]
    # INPI's day can be older than what the record itself tells.
    days = [e.text.strip() for e in root.iter("{*}*") if e.text and str(e.tag).endswith("Date") and not str(e.tag).endswith("ExpiryDate") and re.fullmatch(r"\d{4}-\d\d-\d\d", e.text.strip())]
    newest, told = max((d for d in days if d <= date.today().isoformat()), default=""), updated.get(FR_PARTS[m[1]][0], "")
    later = {"register_updated_note": f"the day INPI gives for the last update of this collection, but this record holds a later one, {newest}: the data is newer than INPI says"} if told and newest > told else {}
    _save(a.out, _inpi_mark(
        m[1], number, updated, **later, mark=said("MarkVerbalElementText"), owner=names("Holder") or names("Applicant"), status=said("MarkCurrentStatusCode"), status_date=_day(said("MarkCurrentStatusDate")), filing_date=_day(said("ApplicationDate")),
        registration_date=_day(said("RegistrationDate")), expiry_date=_day(said("ExpiryDate")), mark_kind=said("MarkFeature"), territory=", ".join(dict.fromkeys(e.text.strip() for e in root.iterfind(".//{*}DesignatedCountryCode") if e.text)), classes=classes,
    ), ".xml", body, FR_API + path, retrieved_at)


# ---------------- USPTO ----------------


def _us_get(part: str, keys: list[str], accept: str, pace: float) -> tuple[bytes, str]:
    """(body, retrieved_at) of one TSDR address."""
    status, body, headers, _ = _get(US_API.format(part), pace=pace, headers={"USPTO-API-KEY": keys[0], "Accept": accept})
    _refused("us", status, keys)
    if status != 200:
        # For a number that does not exist TSDR says the same as when it cannot answer: "The status is currently unavailable or data has not yet loaded into the database."
        _failed("us", f"HTTP {status} {body.decode('utf-8', 'replace')}" + (" (USPTO says this also for a number that does not exist: check the number)" if status == 404 else ""), keys)
    return body, headers[RETRIEVED_AT]


def _us_text(number: str, a: argparse.Namespace) -> None:
    m = re.fullmatch(r"(?:SN)?(\d{8})|RN(\d{1,7})|(\d{5,7})", re.sub(r"[/, ]", "", number.upper()))
    if not m:
        die(f"{a.number!r} is not a US number: a serial number of 8 digits, such as 90000001, or a registration number of 5 to 7 digits (a shorter one with RN before it)", EXIT_USAGE, tool=TOOL)
    keys = _keys("us")
    asked = f"sn{m[1]}" if m[1] else f"rn{(m[2] or m[3]).zfill(7)}"
    # USPTO allows 60 requests a minute.
    body, retrieved_at = _us_get(f"{asked}/info", keys, "application/xml", 1.0)
    try:
        root = etree.fromstring(body, etree.XMLParser(resolve_entities=False, huge_tree=True))
    except etree.XMLSyntaxError:
        root = None
    marks = [] if root is None else root.findall(".//{*}TrademarkBag/{*}Trademark")
    # Each path starts at the mark itself: its history holds the numbers, words and owners of many other marks.
    said = lambda path, at=None: ((marks[0] if at is None else at).findtext("/".join("{*}" + p for p in path.split("/"))) or "").strip()  # noqa: E731
    serial, registration = (said("ApplicationNumber/ApplicationNumberText"), said("RegistrationNumber").lstrip("0")) if len(marks) == 1 else ("", "")
    if not re.fullmatch(r"\d{8}", serial) or (serial != m[1] if m[1] else registration != asked[2:].lstrip("0")):
        _failed("us", f"the answer is not the record {asked}: {body[:200].decode('utf-8', 'replace')}", keys)
    owners = [(int(n) if (n := next((v for k, v in p.attrib.items() if k.endswith("sequenceNumber")), "")).isdigit() else 0, said("Contact/Name/EntityName", p) or said("Contact/Name/PersonName/PersonFullName", p)) for p in marks[0].iterfind("{*}ApplicantBag/{*}Applicant")]
    latest = max((n for n, _ in owners), default=0)  # 10 the first applicant, 20 the owner at publication, 30 the first registrant, then each later one
    classes = []
    for g in marks[0].iterfind("{*}GoodsServicesBag/{*}GoodsServices"):
        # Old records name a former US class first: the class of the Nice Agreement is the one marked so.
        nice = [said("ClassNumber", c) for c in g.iterfind("{*}GoodsServicesClassificationBag/{*}GoodsServicesClassification") if said("ClassificationKindCode", c) == "Nice"]
        goods = " ".join(filter(None, (said("GoodsServicesDescriptionText", c) for c in g.iterfind("{*}ClassDescriptionBag/{*}ClassDescription"))))
        state = " ".join(filter(None, (said("NationalStatusBag/NationalStatus/NationalStatusExternalDescriptionText", c) for c in g.iterfind("{*}ClassDescriptionBag/{*}ClassDescription"))))
        classes += [{"class": int(n) if n.isdigit() else n, "goods_services": goods + (f" [status of this class: {state}]" if state not in ("", "ACTIVE") else "")} for n in nice or [None]]
    row = _mark(
        "us",
        number=serial,
        registration_number=registration or None,
        mark=said("MarkRepresentation/MarkReproduction/WordMarkSpecification/MarkVerbalElementText"),
        owner="; ".join(dict.fromkeys(name for n, name in owners if n == latest and name)),
        status=said("NationalTrademarkInformation/MarkCurrentStatusExternalDescriptionText"),
        status_date=_day(said("MarkCurrentStatusDate")),
        filing_date=_day(said("ApplicationDate")),
        registration_date=_day(said("RegistrationDate")),
        renewal_date=_day(said("NationalTrademarkInformation/RenewalDate")) or None,
        mark_kind=said("MarkCategory"),
        classes=classes,
        citation_url=f"https://tsdr.uspto.gov/#caseNumber={serial}&caseSearchType=US_APPLICATION&caseType=DEFAULT&searchType=statusSearch",
    )
    # USPTO allows 4 PDFs a minute, yet refused one that came 20 seconds after another.
    shown, shown_at = _us_get(f"sn{serial}/download.pdf", keys, "application/pdf", 60.0)
    if not re.search(rf"(?<!\d){serial}(?!\d)", re.sub(r"(?<=\d)[/,](?=\d)", "", pdf_text(shown))):
        _failed("us", f"the PDF does not name the serial number {serial}", keys)
    history = [f"History {_day(said('MarkEventDate', e))}: {said('NationalMarkEvent/MarkEventDescriptionText', e)}" for e in marks[0].iterfind("{*}MarkEventBag/{*}MarkEvent")]
    _save(a.out, row, ".xml", body, US_API.format(f"{asked}/info"), retrieved_at, history)
    write_artifact(
        a.out, f"TM_us_{serial}.pdf", shown, kind="data", source_url=US_API.format(f"sn{serial}/download.pdf"), retrieved_at=shown_at, citation_url=row["citation_url"], version_or_as_of=_law._today8(),
        extra={"number": serial, "office": "us", "register": row["register"], "territory": row["territory"], "identity": "confirmed", "format": "pdf", "made_on_request": True},
    )


# ---------------- commands ----------------


def _none(office: str, what: str) -> None:
    die(f"{what} in the {OFFICES[office].register}. This does not show that a name can be used. {NOT_CHECKED}", EXIT_NOT_FOUND, tool=TOOL)


def _save(out: str, row: dict[str, Any], ext: str, body: bytes, url: str, retrieved_at: str, more: list[str] | None = None) -> None:
    # The day of the register's last update stands in the head only: in the text it would look like a change in every recheck.
    said = {k: v for k, v in row.items() if k not in ("classes", "citation_url", "not_given", "register", "register_updated", "register_updated_note") and v}
    lines = [f"{k.replace('_', ' ').capitalize()}: {v}" for k, v in said.items()]
    lines += [f"{'Class ' + str(c['class']) if c['class'] else 'Goods and services, without a class'}: {c['goods_services'] or ''}" for c in row["classes"]]
    lines += more or []
    if row["not_given"]:
        info(f"the {row['register']} did not give: {', '.join(row['not_given'])}. Look at {row['citation_url']}", tool=TOOL)
    save_document(
        out, safe_filename(f"TM_{row['office']}_{row['number']}"), ext, body, "\n\n".join(lines), kind="data", title=f"{row['register']}: {row['number']}",
        fields={**{k: v for k, v in row.items() if k != "citation_url"}, "classes": [c["class"] for c in row["classes"] if c["class"]], "version_or_as_of": _law._today8(), "identity": "confirmed"},
        source_url=url, retrieved_at=retrieved_at, citation_url=row["citation_url"], min_text=0,
    )


def cmd_search(a: argparse.Namespace) -> None:
    name = " ".join(a.name.split())
    o = OFFICES[a.office]
    if not re.search(r"\w", name) or not name.isprintable() or "*" in name:
        die("give the name itself, without *; --match says how it is compared", EXIT_USAGE, tool=TOOL)
    if not 1 <= a.limit <= MAX_ROWS:
        die(f"--limit must be from 1 to {MAX_ROWS}", EXIT_USAGE, tool=TOOL)
    if a.origin and a.office != "tmview":
        die("--origin works only with --office tmview", EXIT_USAGE, tool=TOOL)
    if a.open:
        _open(a.office)
    if a.office == "us":
        die(f"{o.register}: nothing was looked up, because USPTO has no service in which a program can search names. {_by_hand('us')}. With its serial or registration number: fazan law trademark text NUMBER --office us", EXIT_UPSTREAM, tool=TOOL)
    keys = _keys(a.office)
    total, rows = {"eu": _eu_search, "tmview": _tmview_search, "es": _es_search, "inpi": _inpi_search}[a.office](name, a, keys)
    how = f"mark{' from the office ' + a.origin if a.origin else ''} whose text {'contains' if a.match == 'contains' else 'is exactly'} {name!r}"
    if total and not rows:
        _failed(a.office, f"up to {total} marks may have this name, and none of those the office sent has it: give a longer name, or --match exact", keys)
    if not rows:
        _none(a.office, f"no {how}{' (search each of its words alone too)' if ' ' in name else ''}")
    upto = "up to " if a.office in ("inpi", "tmview") and total > len(rows) else ""  # not all that these found has the name
    rows, total = rows[: a.limit], max(total, len(rows))
    for r in rows:
        for c in r["classes"]:
            if len(c["goods_services"] or "") > MAX_TERMS:
                c["goods_services"] = c["goods_services"][:MAX_TERMS] + " [...]"
        _row(**r, match=a.match, fetch=f"fazan law trademark text {r['number']} --office {a.office}")
    part = f"THE LIST IS NOT COMPLETE: only {len(rows)} of {upto}{total} are shown (--limit goes up to {MAX_ROWS}; a longer name finds fewer). " if len(rows) < total else ""
    info(f"{part}{upto.capitalize()}{total} record(s) in the {o.register}{', of any status,' if a.office != 'inpi' else ''} for a {how}. {NOT_CHECKED}", tool=TOOL)


def cmd_text(a: argparse.Namespace) -> None:
    if a.open:
        _open(a.office)
    if not OFFICES[a.office].keys:
        _keys(a.office)  # says how to do it by hand
    {"eu": _eu_text, "tmview": _tmview_text, "es": _es_text, "inpi": _inpi_text, "us": _us_text}[a.office](a.number.strip(), a)


def add_parser(top: Any) -> None:
    keys = "; ".join(f"{k}: {' and '.join(o.keys)}" for k, o in OFFICES.items() if o.keys)
    tm = top.add_parser(
        "trademark",
        help="Trademark registers: search a name (EU, EU countries in TMview, Spain, France with WIPO), save one record (also US); needs the office's free key",
        description="Search or read official trademark registers (eu, tmview, es, inpi; text also reads us; uk and wipo open in your browser with --open). Free API keys come from environment variables: run `fazan doctor` to check which keys are set.",
    ).add_subparsers(dest="cmd", required=True)
    about = f"Keys are read from the environment ({keys}). eu and tmview were tried only against EUIPO's sandbox (test data), es not yet with a key: compare the first result with the office's page. The registers for uk and wipo have no service for programs: --open shows the page in your browser."
    open_help = "Also open the office's own search page in your browser, for you to search"
    p = tm.add_parser(
        "search", help="Marks in ONE register whose text contains, or is exactly, a name",
        description=f"Marks in one register whose text contains, or is exactly, a name. Nothing found does not show that the name can be used. {NOT_CHECKED}. {about}",
    )
    p.add_argument("name", help="trademark name to search for")
    p.add_argument("--office", required=True, choices=list(OFFICES), help="Register to search: eu (EUIPO), tmview (EU national registers via EUIPO), es (Spain, OEPM), inpi (France, plus copies of EU and WIPO marks). For us, uk, and wipo, search by hand (--open opens the page)")
    p.add_argument("--match", default="contains", choices=["contains", "exact"], help="How the text of the mark is compared, without regard to capitals, spaces and hyphens (es: as OEPM does it); no office here offers programs a search for similar names")
    p.add_argument("--origin", type=str.upper, choices=TMVIEW_FROM, metavar="OFFICE", help=f"tmview: only the marks of one office ({', '.join(TMVIEW_FROM)}); BX is Belgium, the Netherlands and Luxembourg, EM is EUIPO")
    p.add_argument("--limit", type=int, default=20, help=f"Most rows shown, up to {MAX_ROWS}")
    p.add_argument("--open", action="store_true", help=open_help)
    p.set_defaults(fn=cmd_search)
    p = tm.add_parser("text", help="Save one record by its number: the office's own file and its text", description=f"Save one record by its number: the office's own file and its text. {about}")
    p.add_argument("number", help="eu: 018000001 or W01000001; es: M1000001 (M, N, R or H before the digits); inpi: FR, EU or WO and the number; tmview: ES500000001000001, as its search shows it; us: serial number of 8 digits, or registration number")
    p.add_argument("--office", required=True, choices=list(OFFICES), help="Register to read: eu, tmview, es, inpi, us. For uk and wipo, open by hand (--open)")
    p.add_argument("--lang", default="en", help="eu and tmview: language of the goods and services, 2 letters; without that language EUIPO gives the first language of the application")
    p.add_argument("--out", default="./sources", help="Output directory (default: ./sources)")
    p.add_argument("--open", action="store_true", help=open_help)
    p.set_defaults(fn=cmd_text)
