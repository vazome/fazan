"""Trademark registers: a search by name (EU, Spain) and one record by its number (EU, Spain, US).

Registered as `fazan law trademark ...` by fazan/law.py. Each office gives programs its data only with a free key, read from the
environment. The registers of WIPO and the UK are for people: the commands say which page to open.
Built from the offices' own documents (EUIPO: OpenAPI "Trademark search" 1.1.0; OEPM: WSDL and manual of the "Localizador de Marcas"
service; USPTO: TSDR API guide of 2020), not yet tried with a real key.
"""
from __future__ import annotations

import argparse
import os
import re
from typing import Any, NamedTuple
from urllib.parse import urlencode

from lxml import etree

from fazan import _law
from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info, parse_json, safe_filename
from fazan._law import pdf_text, save_document
from fazan.es_sources import _row

TOOL = "law"
EU_API = "https://api.euipo.europa.eu/trademark-search/trademarks"
EU_TOKEN = "https://euipo.europa.eu/cas-server-webapp/oidc/accessToken"
ES_API = "https://consultas2.oepm.es/WSLocalizador/LDMWS"
ES_NS = "http://webservice.localizador.oepm.es/"
SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
US_API = "https://tsdrapi.uspto.gov/ts/cd/casestatus/sn{}/download.pdf"
MAX_ROWS = 100  # the most EUIPO gives in one answer
MAX_TERMS = 300  # characters of goods and services per class in a search row; `text` saves all of them
NOT_CHECKED = "Not checked: names that look or sound alike, names used without registration, company names, and every other register"


class Office(NamedTuple):
    register: str
    territory: str
    page: str  # where a person searches
    keys: tuple[str, ...] = ()
    get_key: str = ""


OFFICES = {
    "eu": Office(
        "EU trademark register (EUIPO)", "European Union", "https://euipo.europa.eu/eSearch/", ("EUIPO_CLIENT_ID", "EUIPO_CLIENT_SECRET"),
        'Register an app at https://dev.euipo.europa.eu and subscribe it to "Trademark search" (free; EUIPO asks for proof of identity and approves each request)',
    ),
    "es": Office(
        "Spanish trademark register (OEPM)", "Spain", "https://consultas2.oepm.es/LocalizadorWeb/", ("OEPM_USER", "OEPM_PASSWORD"),
        "Ask OEPM for a user name for the web service LOCALIZADOR MARCAS (free): https://www.oepm.es/es/sobre-OEPM/servicios-al-ciudadano/servicios-gratuitos/Servicios-web-de-la-OEPM/acceso-a-servicios-web/",
    ),
    "us": Office(
        "US trademark register (USPTO)", "United States", "https://tmsearch.uspto.gov/", ("USPTO_API_KEY",),
        "Ask for a TSDR key with a USPTO.gov account (free): https://account.uspto.gov/api-manager/",
    ),
    "uk": Office("UK trademark register (UK IPO)", "United Kingdom", "https://www.gov.uk/search-for-trademark"),
    "wipo": Office("WIPO Global Brand Database", "the offices it lists", "https://branddb.wipo.int/"),
}
BY_HAND = {
    "uk": "The register's robots.txt keeps all programs out, and no official service for programs was found",
    "wipo": "Its terms of use forbid automated queries, and it shows a human check",
}


def _by_hand(office: str) -> str:
    return (
        f"By hand: open {OFFICES[office].page}, save the page of the mark as a PDF in inbox/, then run "
        'fazan sources add inbox/FILE.pdf "ADDRESS OF THE PAGE" --via user --expect "NUMBER OF THE MARK"'
    )


def _keys(office: str) -> list[str]:
    o = OFFICES[office]
    if not o.keys:
        die(f"{o.register}: not read by this tool. {BY_HAND[office]}. {_by_hand(office)}", EXIT_UPSTREAM, tool=TOOL)
    keys = [os.environ.get(k, "").strip() for k in o.keys]
    if not all(keys):
        die(f"{o.register}: nothing was looked up, because {' and '.join(o.keys)} must be set. {o.get_key}. {_by_hand(office)}", EXIT_CREDS, tool=TOOL)
    # An HTTP library that rejects a header quotes it in its error, so a damaged key must not get that far.
    if not all(k.isprintable() and (office == "es" or k.isascii()) for k in keys):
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


def _eu(url: str, keys: list[str], **kw: Any) -> tuple[int, Any, bytes, str]:
    """(status, JSON, body, retrieved_at) of one EUIPO address, with a fresh token."""
    form = urlencode({"client_id": keys[0], "client_secret": keys[1], "grant_type": "client_credentials", "scope": "uid"}).encode()
    status, body, _, _ = _get(EU_TOKEN, pace=1.0, body=form, headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    _refused("eu", status, keys)
    login = parse_json(body, "EUIPO's login", tool=TOOL) if status == 200 else None
    token = login.get("access_token") if isinstance(login, dict) else None
    if not (isinstance(token, str) and token.isascii() and token.isprintable()):
        _failed("eu", f"EUIPO's login gave no token (HTTP {status})", keys)
    headers = {"Accept": "application/json", "Authorization": f"Bearer {token}", "X-IBM-Client-Id": keys[0], **kw.pop("headers", {})}
    status, body, got, _ = _get(url, pace=1.0, headers=headers, **kw)
    _refused("eu", status, keys)
    if status == 200:
        return status, parse_json(body, "EUIPO", tool=TOOL), body, got[RETRIEVED_AT]
    if status != 404:
        _failed("eu", f"HTTP {status} {body.decode('utf-8', 'replace')}", [*keys, token])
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


def _eu_search(name: str, match: str, limit: int, keys: list[str]) -> tuple[int, list[dict[str, Any]]]:
    # EUIPO does not say whether capitals matter, and a search that missed "DOG" for "dog" would look like a free name.
    spellings = dict.fromkeys((name, name.upper(), name.lower(), name.title()))
    star = "*" if match == "contains" else ""
    # Its examples show the asterisk only without quotes, so quotes are used only for the names that need them.
    quoted = lambda v: v if re.fullmatch(r"[^\"'();,=!~<>\\\s]+", v) else '"' + re.sub(r'(["\\])', r"\\\1", v) + '"'  # noqa: E731
    query = " or ".join(f"wordMarkSpecification.verbalElement=={quoted(star + s + star)}" for s in spellings)
    status, found, body, _ = _eu(EU_API, keys, params={"query": query, "page": 0, "size": max(10, limit)})
    try:
        if status == 404:
            raise KeyError("HTTP 404")
        return int(found["totalElements"]), [_eu_mark(t, [{"class": c, "goods_services": None} for c in t["niceClasses"]]) for t in found["trademarks"]]
    except (KeyError, TypeError, ValueError, AttributeError):
        _failed("eu", f"the answer is not the result list that EUIPO documents: {body.decode('utf-8', 'replace')}", keys)


def _eu_text(number: str, a: argparse.Namespace) -> None:
    number = number.upper().zfill(9) if number.isdigit() else number.upper()
    if not re.fullmatch(r"\d{9}|W\d{8}[A-Z]?", number):
        die(f"{a.number!r} is not a number of the EU register, such as 018000001, or W01000001 for an international registration", EXIT_USAGE, tool=TOOL)
    keys = _keys("eu")
    url = f"{EU_API}/{number}"
    status, t, body, retrieved_at = _eu(url, keys, headers={"Accept-Language": a.lang})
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


def _es_search(name: str, match: str, limit: int, keys: list[str]) -> tuple[int, list[dict[str, Any]]]:
    words = etree.Element("denominacion")
    words.text = name
    how = "CONTENGA" if match == "contains" else "CONSISTA_EN"
    ask = (
        "<signoDistintivo><id><modalidad>TODAS</modalidad><numero/><bis/></id>"
        f"<denominacion>{etree.tostring(words, encoding='unicode')}<criterio>{how}</criterio></denominacion><tipoDeSignoDistintivo i:nil=\"true\"/></signoDistintivo>"
    )
    total, found, _ = _es("buscarSignoDistintivo", ask, keys, limit)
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


# ---------------- USPTO ----------------


def _us_text(number: str, a: argparse.Namespace) -> None:
    number = re.sub(r"[/, ]", "", number)
    if not re.fullmatch(r"\d{8}", number):
        die(f"{a.number!r} is not a US serial number: 8 digits, such as 90000001. A registration number (7 digits) is not enough: its page on https://tsdr.uspto.gov/ shows the serial number", EXIT_USAGE, tool=TOOL)
    keys = _keys("us")
    url = US_API.format(number)
    # USPTO allows 4 PDFs a minute.
    status, body, headers, _ = _get(url, pace=15.0, headers={"USPTO-API-KEY": keys[0], "Accept": "application/pdf"})
    _refused("us", status, keys)
    if status == 404:
        _none("us", f"no record {number}")
    if status != 200:
        _failed("us", f"HTTP {status}", keys)
    text = pdf_text(body)
    identity = "confirmed" if re.search(rf"(?<!\d){number}(?!\d)", re.sub(r"(?<=\d)[/,](?=\d)", "", text)) else "unconfirmed"
    _law._warn_identity(identity, number)
    # shortcut: mark, owner and dates stay in the text of the PDF, read them into fields once USPTO publishes the format of its XML again
    info("mark, owner, status, dates and classes are in the text of the PDF: read them there", tool=TOOL)
    o = OFFICES["us"]
    save_document(
        a.out, f"TM_us_{number}", ".pdf", body, text, kind="data", title=f"{o.register}: {number}",
        fields={"number": number, "office": "us", "register": o.register, "territory": o.territory, "version_or_as_of": _law._today8(), "identity": identity},
        source_url=url, retrieved_at=headers[RETRIEVED_AT], citation_url=f"https://tsdr.uspto.gov/#caseNumber={number}&caseSearchType=US_APPLICATION&caseType=DEFAULT&searchType=statusSearch",
    )


# ---------------- commands ----------------


def _none(office: str, what: str) -> None:
    die(f"{what} in the {OFFICES[office].register}. This does not show that a name can be used. {NOT_CHECKED}", EXIT_NOT_FOUND, tool=TOOL)


def _save(out: str, row: dict[str, Any], ext: str, body: bytes, url: str, retrieved_at: str) -> None:
    said = {k: v for k, v in row.items() if k not in ("classes", "citation_url", "not_given", "register") and v}
    lines = [f"{k.replace('_', ' ').capitalize()}: {v}" for k, v in said.items()]
    lines += [f"Class {c['class']}: {c['goods_services'] or ''}" for c in row["classes"]]
    if row["not_given"]:
        info(f"the {row['register']} did not give: {', '.join(row['not_given'])}. Look at {row['citation_url']}", tool=TOOL)
    save_document(
        out, safe_filename(f"TM_{row['office']}_{row['number']}"), ext, body, "\n\n".join(lines), kind="data", title=f"{row['register']}: {row['number']}",
        fields={**{k: v for k, v in row.items() if k != "citation_url"}, "classes": [c["class"] for c in row["classes"]], "version_or_as_of": _law._today8(), "identity": "confirmed"},
        source_url=url, retrieved_at=retrieved_at, citation_url=row["citation_url"], min_text=0,
    )


def cmd_search(a: argparse.Namespace) -> None:
    name = " ".join(a.name.split())
    o = OFFICES[a.office]
    if not re.search(r"\w", name) or not name.isprintable() or "*" in name:
        die("give the name itself, without *; --match says how it is compared", EXIT_USAGE, tool=TOOL)
    if not 1 <= a.limit <= MAX_ROWS:
        die(f"--limit must be from 1 to {MAX_ROWS}", EXIT_USAGE, tool=TOOL)
    if a.office == "us":
        die(f"{o.register}: nothing was looked up, because USPTO has no service in which a program can search names. {_by_hand('us')}. With its serial number: fazan law trademark text NUMBER --office us", EXIT_UPSTREAM, tool=TOOL)
    keys = _keys(a.office)
    total, rows = (_eu_search if a.office == "eu" else _es_search)(name, a.match, a.limit, keys)
    how = f"mark whose text {'contains' if a.match == 'contains' else 'is exactly'} {name!r}"
    if total and not rows:
        _failed(a.office, f"{total} marks were found but none was given", keys)
    if not rows:
        _none(a.office, f"no {how}{' (search each of its words alone too)' if ' ' in name else ''}")
    rows, total = rows[: a.limit], max(total, len(rows))
    for r in rows:
        for c in r["classes"]:
            if len(c["goods_services"] or "") > MAX_TERMS:
                c["goods_services"] = c["goods_services"][:MAX_TERMS] + " [...]"
        _row(**r, match=a.match, fetch=f"fazan law trademark text {r['number']} --office {a.office}")
    part = f"THE LIST IS NOT COMPLETE: only {len(rows)} of {total} are shown (--limit goes up to {MAX_ROWS}; a longer name finds fewer). " if len(rows) < total else ""
    info(f"{part}{total} record(s) in the {o.register}, of any status, for a {how}. {NOT_CHECKED}", tool=TOOL)


def cmd_text(a: argparse.Namespace) -> None:
    if a.office not in ("eu", "es", "us"):
        _keys(a.office)  # says how to do it by hand
    {"eu": _eu_text, "es": _es_text, "us": _us_text}[a.office](a.number.strip(), a)


def add_parser(top: Any) -> None:
    keys = "; ".join(f"{k}: {' and '.join(o.keys)}" for k, o in OFFICES.items() if o.keys)
    tm = top.add_parser("trademark", help="Trademark registers: search a name (EU, Spain), save one record (EU, Spain, US); needs the office's free key").add_subparsers(dest="cmd", required=True)
    about = f"Keys are read from the environment ({keys}). For uk and wipo the command only says which page a person has to open."
    p = tm.add_parser(
        "search", help="Marks in ONE register whose text contains, or is exactly, a name",
        description=f"Marks in one register whose text contains, or is exactly, a name. Nothing found does not show that the name can be used. {NOT_CHECKED}. {about}",
    )
    p.add_argument("name")
    p.add_argument("--office", required=True, choices=list(OFFICES), help="The register to read: eu EUIPO, es OEPM; us, uk and wipo: by hand")
    p.add_argument("--match", default="contains", choices=["contains", "exact"], help="How the text of the mark is compared; neither office offers programs a search for similar names")
    p.add_argument("--limit", type=int, default=20, help=f"Most rows shown, up to {MAX_ROWS}")
    p.set_defaults(fn=cmd_search)
    p = tm.add_parser("text", help="Save one record by its number: the office's own file and its text", description=f"Save one record by its number: the office's own file and its text. {about}")
    p.add_argument("number", help="eu: 018000001 or W01000001; es: M1000001 (M, N, R or H before the digits); us: serial number of 8 digits")
    p.add_argument("--office", required=True, choices=list(OFFICES))
    p.add_argument("--lang", default="en", help="eu: language of the goods and services, 2 letters; without that language EUIPO gives the first language of the application")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
