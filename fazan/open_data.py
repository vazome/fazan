"""Data sets in the official open data portals of the EU and of countries: find one, see what it holds, and save one named file of it.

Registered as `fazan law open-data ...` by fazan/law.py. These are data and never law. A portal is a catalogue: its files mostly sit on
hosts of others, so an address from it is opened only over https, on the open internet and up to a size, and nothing in it is run or
unpacked. A new portal is a row of PORTALS; its terms are read first.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import html
import json
import re
from typing import Any, Callable, NamedTuple
from urllib.parse import quote, urljoin, urlsplit

from fazan import sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, Stop, cached_get, die, foreign_fault, info, safe_filename, write_artifact
from fazan._law import FRESH_S
from fazan.es_sources import _row
from fazan.stored import local_day

TOOL = "law"
DAY_S = 86400
MAX_ANSWER = 30_000_000
MAX_SETS = 50
MAX_FILES = 200
MAX_MB = 200
MAX_HOPS = 5
NOT_STATED = "not stated"
# No portal has a set with this word. One that finds sets for it does not look at the words it is asked for.
NO_WORD = "zzqxkwv"


@dataclass(frozen=True)
class Portal:
    name: str
    reader: str  # a key of READERS
    api: str
    page: str  # address of a set for people
    terms: str  # "" when no page of terms was found
    langs: tuple[str, ...] = ("en",)
    pause: float = 1.0  # seconds between two requests
    stores: tuple[str, ...] = ()  # hosts where the portal itself keeps files; its terms cover them, and robots.txt is for crawlers


PORTALS = {
    "eu": Portal("European Union, with the sets of the national portals", "hub", "https://data.europa.eu/api/hub/search", "https://data.europa.eu/data/datasets/{id}", "https://data.europa.eu/en/copyright-notice"),
    "at": Portal("Austria", "hub", "https://www.data.gv.at/api/hub/search", "https://www.data.gv.at/datasets/{id}", "https://www.data.gv.at/info/nutzungsbedingungen", ("de",)),
    "ca": Portal("Canada", "ckan", "https://open.canada.ca/data/en", "https://open.canada.ca/data/en/dataset/{id}", "https://open.canada.ca/en/open-government-licence-canada"),
    "ch": Portal("Switzerland", "ckan", "https://ckan.opendata.swiss", "https://opendata.swiss/dataset/{name}", "https://opendata.swiss/en/terms-of-use", ("de", "fr", "it", "en")),
    "de": Portal("Germany", "ckan", "https://www.govdata.de/ckan", "https://www.govdata.de/suche/daten/{name}", "https://www.govdata.de/nutzungshinweise", ("de",)),
    "dk": Portal("Denmark, municipalities and regions", "ckan", "https://admin.opendata.dk", "https://www.opendata.dk/dataset/{id}", "", ("da",)),
    "fi": Portal("Finland", "ckan", "https://avoindata.suomi.fi/data", "https://avoindata.suomi.fi/data/en_GB/dataset/{name}", "", ("fi", "sv", "en")),
    "fr": Portal("France", "udata", "https://www.data.gouv.fr/api/1", "", "https://www.data.gouv.fr/pages/legal/cgu", ("fr",), stores=("static.data.gouv.fr",)),
    "ie": Portal("Ireland", "ckan", "https://data.gov.ie", "https://data.gov.ie/dataset/{name}", "https://data.gov.ie/pages/opendatalicence"),
    "it": Portal("Italy", "ckan", "https://www.dati.gov.it/opendata", "https://www.dati.gov.it/view-dataset/dataset?id={id}", "https://www.dati.gov.it/note-legali", ("it",)),
    "jp": Portal("Japan", "ckan", "https://data.e-gov.go.jp/data", "https://data.e-gov.go.jp/data/dataset/{name}", "https://data.e-gov.go.jp/info/terms", ("ja",)),
    "lu": Portal("Luxembourg", "udata", "https://data.public.lu/api/1", "", "https://data.public.lu/en/pages/legal/terms/", ("fr",)),
    "nl": Portal("Netherlands", "ckan", "https://data.overheid.nl/data", "https://data.overheid.nl/dataset/{name}", "", ("nl",)),
    "pt": Portal("Portugal", "udata", "https://dados.gov.pt/api/1", "", "https://dados.gov.pt/pt/termos-de-utilizacao", ("pt",)),
    "uk": Portal("United Kingdom", "ckan", "https://ckan.publishing.service.gov.uk", "https://www.data.gov.uk/dataset/{id}/{name}", "https://www.data.gov.uk/privacy-and-terms"),
    # its robots.txt asks for ten seconds between two requests
    "us": Portal("United States", "us", "https://catalog.data.gov/api/v1", "https://catalog.data.gov/dataset/{id}", "https://data.gov/privacy-policy/", pause=10.0),
}
# Countries whose own portal is not read here. The EU portal collects their sets, and can be limited to them.
THROUGH_EU = {
    "al": "Albania", "be": "Belgium", "bg": "Bulgaria", "cy": "Cyprus", "cz": "Czechia", "ee": "Estonia", "es": "Spain", "gr": "Greece", "hr": "Croatia", "hu": "Hungary", "is": "Iceland", "li": "Liechtenstein",
    "lt": "Lithuania", "lv": "Latvia", "md": "Moldova", "me": "Montenegro", "mt": "Malta", "no": "Norway", "pl": "Poland", "ro": "Romania", "rs": "Serbia", "se": "Sweden", "si": "Slovenia", "sk": "Slovakia", "ua": "Ukraine",
}


# ---------------- plain values out of what a portal sends ----------------


def _text(value: Any, langs: tuple[str, ...] = ("en",)) -> str:
    """One line of plain text. Of a text in several languages, the first of these that is there."""
    if isinstance(value, dict):
        value = next((value[k] for k in (*langs, "en", *value) if isinstance(value.get(k), str) and value[k].strip()), "")
    if isinstance(value, list):
        value = next((v for v in value if v), "")
    if not isinstance(value, str | int | float) or isinstance(value, bool):
        return ""
    return " ".join(html.unescape(re.sub(r"</?[a-zA-Z][^<>]*>", " ", str(value))).split())


def _first(*values: str) -> str:
    return next((v for v in values if v), NOT_STATED)


def _short(value: Any) -> str:
    """The last part of an address in a list of terms: .../file-type/CSV is CSV."""
    text = _text(value)
    return re.split(r"[/#]", text.rstrip("/"))[-1] if text.startswith("http") else text


def _day(value: Any) -> str:
    found = re.match(r"\d{4}(?:-\d\d(?:-\d\d)?)?(?!\d)", _text(value))
    return found[0] if found else ""


def _size(value: Any) -> int | None:
    text = _text(value)
    return int(text) if re.fullmatch(r"\d{1,15}", text) and int(text) else None


def _licence(name: Any, address: Any = None) -> str:
    text, link = _text(name), _text(address)
    if re.fullmatch(r"(?:licen[sc]e )?not[ _-]?specified|unspecified|none|other|unknown", text, re.I):
        text = ""
    return f"{text} ({link})" if text and link.startswith("http") and link != text else text or link


def _licences(own: str, files: list[dict[str, Any]]) -> str:
    """The licence of a set, or those that its files name."""
    named = list(dict.fromkeys(f["licence"] for f in files if f["licence"]))
    if own or not named:
        return own or NOT_STATED
    unsaid = any(not f["licence"] for f in files)
    return "; ".join(named[:3]) + (f" and {len(named) - 3} more" if len(named) > 3 else "") + (", differs by file" if len(named) > 1 else "") + (", and not stated for some files" if unsaid else "")


def _file(portal: Portal, *, own_id: Any, name: str, kind: str, address: Any, size: Any = None, updated: Any = None, licence: str = "") -> dict[str, Any]:
    url = _text(address)
    try:
        url = urljoin(portal.api + "/", url) if url else ""
    except ValueError:
        pass  # kept as it is: `get` refuses it, and the other files of the set stay readable
    # Some portals give a file no id. The mark of its address stays the same when other files come and go, a number would not.
    return {"file": _text(own_id) or hashlib.sha256(url.encode()).hexdigest()[:12], "name": name or NOT_STATED, "format": kind or NOT_STATED, "bytes": _size(size), "updated": _day(updated) or NOT_STATED, "licence": licence, "url": url}


def _host(url: str) -> str:
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def _dicts(value: Any) -> list[dict[str, Any]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


# ---------------- asking a portal ----------------


def _ask(portal: Portal, path: str, params: dict[str, str] | None, *, ttl_s: int = FRESH_S) -> tuple[int, Any]:
    """(status, JSON or None). Anything but a clear answer or a clear 404 ends the run: an error page must not look like no result."""
    where = _host(portal.api)
    status, body, _, final_url = cached_get(f"{portal.api}/{path}", params=params, headers={"Accept": "application/json"}, ttl_s=ttl_s, min_interval_s=portal.pause, largest=MAX_ANSWER, tool=TOOL)
    if _host(final_url) != where:
        die(f"{where} sent us on to {final_url}, so its answer was not used", EXIT_UPSTREAM, tool=TOOL)
    if status not in (200, 404):
        die(f"{where} answered HTTP {status}: this says nothing about what the portal holds", EXIT_UPSTREAM, tool=TOOL)
    try:
        return status, json.loads(body)
    except ValueError:
        if status == 404:
            return status, body[:300].decode("utf-8", "replace")
        die(f"{where} answered with something that is not JSON", EXIT_UPSTREAM, tool=TOOL)
    raise AssertionError("unreachable")


def _broken(portal: Portal, what: str) -> None:
    die(f"{_host(portal.api)} answered in another form than expected ({what}): this says nothing about what the portal holds", EXIT_UPSTREAM, tool=TOOL)


class Found(NamedTuple):
    total: int | None  # None: there are more than were sent, and the portal does not say how many
    sets: list[dict[str, Any]]


def _found(portal: Portal, total: Any, rows: Any, limit: int, read: Callable[[Portal, dict[str, Any]], dict[str, Any]]) -> Found:
    """Checks the numbers of a search against each other."""
    if isinstance(total, bool) or not isinstance(total, int) or total < 0 or not isinstance(rows, list) or len(_dicts(rows)) != len(rows):
        _broken(portal, "no list of sets with its number")
    if len(rows) > limit or len(rows) > total or (total and not rows):
        _broken(portal, f"{total} sets found, {limit} asked for, {len(rows)} sent")
    return Found(total, [read(portal, r) for r in rows])


# CKAN, the program behind most national portals


def _ckan_set(portal: Portal, r: dict[str, Any]) -> dict[str, Any]:
    extras = {_text(e.get("key")): e.get("value") for e in _dicts(r.get("extras"))}
    given, body = r.get("publisher"), _dict(r.get("organization"))
    files = [
        _file(
            portal, own_id=f.get("id"), name=_text(f.get("name_translated") or f.get("name"), portal.langs) or _text(f.get("title"), portal.langs) or _text(f.get("description"), portal.langs)[:100],
            kind=_short(f.get("format")) or _short(f.get("media_type") or f.get("mimetype")), address=f.get("download_url") or f.get("url"), size=f.get("size") or f.get("byte_size"),
            updated=f.get("modified") or f.get("last_modified"), licence=_licence(f.get("license_title") or f.get("license") or f.get("license_id")),
        )
        for f in _dicts(r.get("resources"))
    ]
    start, end = _day(r.get("temporal_start")), _day(r.get("temporal_end"))
    return {
        "id": _text(r.get("id")), "name": _text(r.get("name")), "title": _text(r.get("title"), portal.langs) or _text(r.get("title_translated"), portal.langs) or _text(r.get("name")),
        "publisher": _first(_text(given.get("name"), portal.langs) if isinstance(given, dict) else _text(given), _text(extras.get("publisher_name")), _text(r.get("holder_name")), _text(body.get("title"), portal.langs)),
        "official": None, "updated": _first(_day(r.get("modified")), _day(r.get("last_modified")), _day(r.get("updated")), _day(extras.get("dcat_modified")), _day(extras.get("modified"))),
        "published": _first(_day(r.get("issued")), _day(r.get("date_published")), _day(r.get("date_released")), _day(extras.get("dcat_issued")), _day(extras.get("issued"))), "entry_changed": _day(r.get("metadata_modified")),
        "period": f"{start or '?'} to {end or '?'}" if start or end else "", "about": _text(r.get("notes_translated"), portal.langs) or _text(r.get("notes"), portal.langs) or _text(r.get("description"), portal.langs),
        "licence": _licences(_licence(r.get("license_title") or r.get("license_id"), r.get("license_url")), files), "files": files,
    }


def _ckan_search(portal: Portal, words: str, limit: int, country: str, ttl_s: int) -> Found:
    status, data = _ask(portal, "api/3/action/package_search", {"q": words, "rows": str(limit)}, ttl_s=ttl_s)
    result = _dict(_dict(data).get("result"))
    if status != 200 or _dict(data).get("success") is not True:
        _broken(portal, "the search did not succeed")
    return _found(portal, result.get("count"), result.get("results"), limit, _ckan_set)


def _ckan_one(portal: Portal, set_id: str) -> dict[str, Any] | None:
    status, data = _ask(portal, "api/3/action/package_show", {"id": set_id})
    data = _dict(data)
    if status == 404 and data.get("success") is False and "Not Found" in _text(_dict(data.get("error")).get("__type")):
        return None
    if status != 200 or data.get("success") is not True or not isinstance(data.get("result"), dict):
        _broken(portal, f"HTTP {status} for the set: its id can be wrong, or the portal has moved")
    return _ckan_set(portal, data["result"])


# udata, the program of the French portal


def _udata_set(portal: Portal, r: dict[str, Any]) -> dict[str, Any]:
    body, owner = _dict(r.get("organization")), _dict(r.get("owner"))
    kinds = {_text(b.get("kind")) for b in _dicts(body.get("badges"))}
    # Anyone can publish there. None: the portal does not say that this is a private person, a company or an association.
    private = not body or bool(kinds & {"company", "association"}) and "public-service" not in kinds
    files = [
        _file(portal, own_id=f.get("id"), name=_text(f.get("title")), kind=_text(f.get("format")) or _text(f.get("mime")), address=f.get("url"), size=f.get("filesize"), updated=f.get("last_modified"))
        for f in _dicts(r.get("resources"))
    ]
    time = _dict(r.get("temporal_coverage"))
    start, end = _day(time.get("start")), _day(time.get("end"))
    return {
        "id": _text(r.get("id")), "name": _text(r.get("slug")), "title": _text(r.get("title")),
        "publisher": _first(_text(body.get("name")), "a private user of the portal" if owner else ""),
        "official": False if private else None, "updated": _first(_day(r.get("last_update")), _day(r.get("last_modified"))), "published": _first(_day(r.get("created_at"))), "entry_changed": "",
        "period": f"{start or '?'} to {end or '?'}" if start or end else "", "about": _text(r.get("description")), "licence": _licences(_licence(r.get("license_title") or r.get("license")), []), "files": files,
        "page": _text(r.get("page")),
    }


def _udata_search(portal: Portal, words: str, limit: int, country: str, ttl_s: int) -> Found:
    status, data = _ask(portal, "datasets/", {"q": words, "page_size": str(limit)}, ttl_s=ttl_s)
    if status != 200:
        _broken(portal, "HTTP 404 for a search")
    return _found(portal, _dict(data).get("total"), _dict(data).get("data"), limit, _udata_set)


def _udata_one(portal: Portal, set_id: str) -> dict[str, Any] | None:
    status, data = _ask(portal, f"datasets/{quote(set_id, safe='')}/", None)
    if status == 404 and isinstance(data, dict) and "message" in data:
        return None
    if status != 200 or not isinstance(data, dict):
        _broken(portal, f"HTTP {status} for the set")
    return _udata_set(portal, data)


# piveau, the program of the EU portal and of Austria's


def _hub_set(portal: Portal, r: dict[str, Any]) -> dict[str, Any]:
    details = _dict(_dict(r.get("translation_meta")).get("details"))
    written = tuple(k for k, v in details.items() if _dict(v).get("machine_translated") is False)
    langs = (*written, *portal.langs)

    def licence(f: dict[str, Any]) -> str:
        given = _dict(f.get("license"))
        return _licence(given.get("label") or given.get("description") or given.get("resource"), given.get("resource"))

    files = [
        _file(
            portal, own_id=f.get("id"), name=_text(f.get("title"), langs) or _text(f.get("description"), langs)[:100], kind=_text(_dict(f.get("format")).get("label")) or _text(f.get("media_type")),
            address=f.get("download_url") or f.get("access_url"), size=f.get("byte_size"), updated=f.get("modified"), licence=licence(f),
        )
        for f in _dicts(r.get("distributions"))
    ]
    time = next(iter(_dicts(r.get("temporal"))), {})
    start, end = _day(time.get("gte")), _day(time.get("lte"))
    title, catalogue = _text(r.get("title"), langs), _dict(r.get("catalog"))
    english = _text(_dict(r.get("title")).get("en"))
    return {
        "id": _text(r.get("id")), "name": _text(r.get("id")), "title": title, "title_by_machine": english if english and english != title and "en" not in written else "",
        "publisher": _first(_text(_dict(r.get("publisher")).get("name"), langs), _text(_dict(catalogue.get("publisher")).get("name"), langs)), "official": None,
        "updated": _first(_day(r.get("modified"))), "published": _first(_day(r.get("issued"))), "entry_changed": "", "period": f"{start or '?'} to {end or '?'}" if start or end else "",
        "about": _text(r.get("description"), langs), "licence": _licences("", files), "files": files, "country": _text(_dict(r.get("country")).get("id")), "from_portal": _text(catalogue.get("homepage")) or _text(catalogue.get("id")),
    }


_HUB_FIELDS = "id,title,publisher,modified,issued,country,translation_meta,catalog.id,catalog.homepage,catalog.publisher,distributions.id,distributions.license,distributions.format"


def _hub_search(portal: Portal, words: str, limit: int, country: str, ttl_s: int) -> Found:
    params = {"q": words, "filter": "dataset", "limit": str(limit), "includes": _HUB_FIELDS}
    if country:
        params["facets"] = json.dumps({"country": [country]}, separators=(",", ":"))
    status, data = _ask(portal, "search", params, ttl_s=ttl_s)
    result = _dict(_dict(data).get("result"))
    if status != 200:
        _broken(portal, "HTTP 404 for a search")
    found = _found(portal, result.get("count"), result.get("results"), limit, _hub_set)
    if country and any(s["country"] != country for s in found.sets):
        die(f"{_host(portal.api)} answered with sets of other countries than {country!r}: it did not follow the limit, so nothing is shown", EXIT_UPSTREAM, tool=TOOL)
    return found


def _hub_one(portal: Portal, set_id: str) -> dict[str, Any] | None:
    status, data = _ask(portal, f"datasets/{quote(set_id, safe='')}", None)
    if status == 404 and isinstance(data, str) and re.search(r"\bnot found\s*$", data) and "<" not in data:
        return None
    if status != 200 or not isinstance(_dict(data).get("result"), dict):
        _broken(portal, f"HTTP {status} for the set")
    return _hub_set(portal, data["result"])


# the catalogue of the United States


def _us_set(portal: Portal, r: dict[str, Any]) -> dict[str, Any]:
    d = _dict(r.get("dcat"))
    files = [
        _file(portal, own_id="", name=_text(f.get("title")) or _text(f.get("description"))[:100], kind=_text(f.get("format")) or _text(f.get("mediaType")), address=f.get("downloadURL") or f.get("accessURL"), size=f.get("byteSize"), updated=f.get("modified"))
        for f in _dicts(d.get("distribution"))
    ]
    body, access = _dict(r.get("organization")), _text(d.get("accessLevel"))
    by, kind = _text(_dict(d.get("publisher")).get("name")), _text(body.get("organization_type"))
    return {
        "id": _text(r.get("slug")), "name": _text(r.get("slug")), "title": _text(r.get("title")), "publisher": _first(", ".join(dict.fromkeys(x for x in (by, _text(body.get("name")) + (f" ({kind})" if kind else "")) if x))), "official": None,
        "updated": _first(_day(d.get("modified"))), "published": _first(_day(d.get("issued"))), "entry_changed": "", "period": _text(d.get("temporal")).replace("/", " to "), "about": _text(d.get("description")),
        "licence": _licences(_licence(d.get("license")), []), "files": files, "access": "" if access == "public" else access,
    }


def _us_search(portal: Portal, words: str, limit: int, country: str, ttl_s: int) -> Found:
    status, data = _ask(portal, "search", {"q": words, "per_page": str(limit)}, ttl_s=ttl_s)
    rows = _dict(data).get("results")
    if status != 200 or not isinstance(rows, list) or not isinstance(data.get("sort"), str):
        _broken(portal, "no list of sets")
    found = _found(portal, len(rows), rows, limit, _us_set)
    return Found(None if data.get("after") and len(rows) == limit else len(rows), found.sets)


def _us_one(portal: Portal, set_id: str) -> dict[str, Any] | None:
    status, data = _ask(portal, f"dataset/{quote(set_id, safe='')}", None)
    rows = _dict(data).get("results")
    if status == 404 and rows == []:
        return None
    if status != 200 or not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        _broken(portal, f"HTTP {status} for the set")
    return _us_set(portal, rows[0])


READERS = {"ckan": (_ckan_search, _ckan_one), "udata": (_udata_search, _udata_one), "hub": (_hub_search, _hub_one), "us": (_us_search, _us_one)}


# ---------------- the commands ----------------


def _place(code: str) -> tuple[str, Portal, str]:
    """(code of the portal to ask, the portal, the country it is limited to)."""
    code = code.strip().lower()
    if code in PORTALS:
        return code, PORTALS[code], ""
    if code in THROUGH_EU:
        return "eu", PORTALS["eu"], code
    die(f"{code!r} is no portal that Fazan reads: `fazan law open-data portals` lists them", EXIT_USAGE, tool=TOOL)
    raise AssertionError("unreachable")


def _page(portal: Portal, s: dict[str, Any]) -> str:
    own = s.get("page", "")
    if own and _host(own) == _host(portal.api) and own.startswith("https://"):
        return own
    return portal.page.format(id=quote(s["id"], safe=""), name=quote(s["name"], safe="")) if portal.page else f"{portal.api}/datasets/{quote(s['id'], safe='')}/"


def _head(code: str, portal: Portal, s: dict[str, Any]) -> dict[str, Any]:
    """What a search and `show` both say about a set."""
    row = {k: s[k] for k in ("id", "title", "publisher", "official", "updated", "licence")}
    row |= {k: s[k] for k in ("title_by_machine", "country", "from_portal", "access") if s.get(k)}
    return {**row, "portal": code, "portal_host": _host(portal.api), "citation_url": _page(portal, s)}


def cmd_portals(a: argparse.Namespace) -> None:
    for code, p in PORTALS.items():
        _row(portal=code, name=p.name, address=f"https://{_host(p.page or p.api)}/", terms=p.terms or "no page of terms found", licence="each set names its own, or none")
    for code, name in THROUGH_EU.items():
        _row(portal=code, name=name, address="https://data.europa.eu/", terms=PORTALS["eu"].terms, licence="each set names its own, or none", note=f"the EU portal, limited to {name}: it can hold less than the portal of the country")


def _words(query: str) -> str:
    """The words without the signs that a search program reads as orders. `*:*` would find everything."""
    words = " ".join(re.sub(r"[^\w\s'’.\"-]|(?<!\w)-|(?<!\w)\.", " ", query).split())
    if words.count('"') % 2:
        words = " ".join(words.replace('"', " ").split())
    if not re.search(r"\w", words):
        die("the search needs words", EXIT_USAGE, tool=TOOL)
    return words


def cmd_search(a: argparse.Namespace) -> None:
    if not 1 <= a.limit <= MAX_SETS:
        die(f"--limit must be from 1 to {MAX_SETS}", EXIT_USAGE, tool=TOOL)
    words, shown = _words(a.query), 0
    places = {(code, country): portal for code, portal, country in map(_place, a.portal)}
    for (code, country), portal in places.items():
        search, host = READERS[portal.reader][0], _host(portal.api)
        if country:
            info(f"{country}: Fazan does not read the portal of {THROUGH_EU[country]} itself. This is the EU portal, limited to {THROUGH_EU[country]}, and it can hold less", tool=TOOL)
        found = search(portal, words, a.limit, country, FRESH_S)
        if found.sets and search(portal, NO_WORD, 1, country, DAY_S).total != 0:
            die(f"{host} finds sets for a word that does not exist, so it ignores the words of a search: nothing is shown", EXIT_UPSTREAM, tool=TOOL)
        many = f"{found.total} found" if found.total is not None else f"more than {len(found.sets)} found (the portal does not say how many)"
        info(f"{country or code} ({host}): {many} for {words!r}, {len(found.sets)} shown", tool=TOOL)
        if portal.reader == "hub" and " " in words and '"' not in words:
            info('this portal counts every set that has any of the words: put quotation marks around words that belong together', tool=TOOL)
        shown += len(found.sets)
        for s in found.sets:
            if not s["id"]:
                _broken(portal, "a set without an id")
            formats = sorted({f["format"] for f in s["files"]} - {NOT_STATED})
            _row(**_head(code, portal, s), files=len(s["files"]), formats=formats[:10], matches=found.total, fetch=f"fazan law open-data show {code} {_quoted(s['id'])}")
    if not shown:
        die(f"No set matched {words!r} in {', '.join(a.portal)}. That does not show that no authority keeps such data: try other words, in the language of the country", EXIT_NOT_FOUND, tool=TOOL)


def _quoted(text: str) -> str:
    return text if re.fullmatch(r"[\w.:-]+", text) and not text.startswith("-") else "'" + text.replace("'", "'\\''") + "'"


def _one(code: str, set_id: str) -> tuple[str, Portal, dict[str, Any]]:
    code, portal, country = _place(code)
    if not set_id.isprintable() or not re.search(r"\w", set_id) or len(set_id) > 300:
        die(f"{set_id!r} is not the id of a set: `fazan law open-data search` gives it", EXIT_USAGE, tool=TOOL)
    s = READERS[portal.reader][1](portal, set_id)
    if s is None:
        die(f"{_host(portal.api)} has no set {set_id!r}", EXIT_NOT_FOUND, tool=TOOL)
    if set_id not in (s["id"], s["name"]) or not s["id"]:
        die(f"{_host(portal.api)} answered with another set than {set_id!r}: {s['id']!r}", EXIT_UPSTREAM, tool=TOOL)
    if country and s["country"] != country:
        die(f"{set_id!r} is a set of another country than {country!r}", EXIT_NOT_FOUND, tool=TOOL)
    return code, portal, s


def cmd_show(a: argparse.Namespace) -> None:
    code, portal, s = _one(a.portal, a.id)
    about = s["about"]
    _row(
        **_head(code, portal, s), published=s["published"], **({"entry_changed": s["entry_changed"]} if s["entry_changed"] else {}), **({"period": s["period"]} if s["period"] else {}),
        about=about if len(about) <= 600 else about[:600] + "…", files=len(s["files"]),
    )
    for f in s["files"][:MAX_FILES]:
        fault = foreign_fault(_https(f["url"])) if f["url"] else "the portal gives no address"
        _row(**{**f, "licence": f["licence"] or s["licence"]}, host=_host(f["url"]) or NOT_STATED, **({"not_opened": fault} if fault else {"fetch": f"fazan law open-data get {code} {_quoted(s['id'])} {_quoted(f['file'])}"}))
    if len(s["files"]) > MAX_FILES:
        info(f"{len(s['files']) - MAX_FILES} more files are not shown: see {_page(portal, s)}", tool=TOOL)
    if s["licence"] == NOT_STATED:
        info("no licence is stated, which does not mean that the set is free to use: ask its publisher", tool=TOOL)
    if s["official"] is False:
        info("a private user, a company or an association published this set, not an authority", tool=TOOL)


# ---------------- one file ----------------


def _https(url: str) -> str:
    """The same address over https. A host that has none is not read."""
    try:
        parts = urlsplit(url)
        return parts._replace(scheme="https", netloc=parts.netloc.removesuffix(":80")).geturl() if parts.scheme == "http" else url
    except ValueError:
        return url


def _without_pass(url: str) -> str:
    """An address without its query when that holds a pass for a few minutes, as the stores of Azure and Amazon give one."""
    return url.partition("?")[0] if re.search(r"[?&](?:sig|signature|x-amz-[\w-]+|x-goog-[\w-]+|token|access_token|key-pair-id)=", url, re.I) else url


def _may_open(url: str, portal: Portal) -> None:
    """Ends the run unless this address, which a stranger wrote, may be opened. The connection is checked once more when it is made."""
    if fault := foreign_fault(url):
        die(f"the file is at {url!r}, which was not opened: {fault}", EXIT_UPSTREAM, tool=TOOL)
    better = sources.find(url)[0]
    if better["answer"] == "TOOL":
        die(f"{url} is a law, a judgment or another document that `{better['use']}` reads with its identity and dates: use that", EXIT_USAGE, tool=TOOL)
    known = sources._source_for_url(url)
    if known and known["automation"] == "person_only":
        die(f"{url} is on a site that only a person may open ({known['reason']}): ask the user", EXIT_UPSTREAM, tool=TOOL)
    if _host(url) not in (_host(portal.api), *portal.stores) and not sources._is_official(url) and not sources._robots_allow(url, foreign=True):
        die(f"{_host(url)} asks programs not to read this address (robots.txt). Ask the user to open {url}", EXIT_UPSTREAM, tool=TOOL)


def _download(url: str, portal: Portal, max_mb: int) -> tuple[bytes, dict[str, str], str]:
    for _ in range(MAX_HOPS + 1):
        _may_open(url, portal)
        try:
            status, body, headers, _ = cached_get(url, headers={"Accept": "*/*"}, timeout=120.0, min_interval_s=1.0, follow_redirects=False, foreign=True, largest=max_mb * 1_000_000, tool=TOOL)
        except Stop as exc:
            if "sent more than" in exc.reason:
                info(f"--max-mb raises the limit, up to {MAX_MB}", tool=TOOL)
            raise
        if status in (301, 302, 303, 307, 308) and headers.get("location"):
            try:
                url = urljoin(url, headers["location"])
            except ValueError:
                die(f"{_host(url)} sent us on to something that is no address", EXIT_UPSTREAM, tool=TOOL)
            info(f"the host sent us on to {_without_pass(url)}", tool=TOOL)
            continue
        if status in (404, 410):
            die(f"the portal lists this file, but its host answers HTTP {status}: {_without_pass(url)}", EXIT_NOT_FOUND, tool=TOOL)
        if status != 200 or not body.strip():
            die(f"HTTP {status} or an empty answer for {_without_pass(url)}", EXIT_UPSTREAM, tool=TOOL)
        return body, headers, _without_pass(url)
    die(f"the host sent us on more than {MAX_HOPS} times, last to {url}", EXIT_UPSTREAM, tool=TOOL)
    raise AssertionError("unreachable")


def _ending(body: bytes, stated: str, sent_as: str) -> str:
    """The ending for a file, by its first bytes. "" for a web page. An archive is not looked into."""
    told = f"{stated} {sent_as}".lower()
    head = body[:4096].removeprefix(b"\xef\xbb\xbf").lstrip().lower()
    if body.lstrip().startswith(b"%PDF"):
        return ".pdf"
    if body.startswith(b"PK\x03\x04"):
        return ".xlsx" if re.search(r"xlsx|spreadsheetml", told) else ".ods" if re.search(r"\bods\b|opendocument\.spreadsheet", told) else ".docx" if re.search(r"docx|wordprocessingml", told) else ".zip"
    for start, ending in ((b"\xd0\xcf\x11\xe0", ".xls" if "xls" in told or "excel" in told else ".bin"), (b"\x1f\x8b", ".gz"), (b"PAR1", ".parquet")):
        if body.startswith(start):
            return ending
    if head.startswith(b"<"):
        return "" if re.search(rb"<!doctype html|<html[\s>]", head) else ".xml"
    if "html" in sent_as.lower():
        return ""
    if b"\0" in body[:100_000]:
        return ".bin"
    if head.startswith((b"{", b"[")):
        return ".json"
    return ".csv" if re.search(r"csv|comma-separated", told) else ".txt"


def cmd_get(a: argparse.Namespace) -> None:
    if not 1 <= a.max_mb <= MAX_MB:
        die(f"--max-mb must be from 1 to {MAX_MB}", EXIT_USAGE, tool=TOOL)
    code, portal, s = _one(a.portal, a.id)
    chosen = [f for f in s["files"] if f["file"] == a.file]
    if not chosen:
        die(f"the set {s['id']} has no file {a.file!r}: `fazan law open-data show {code} {_quoted(s['id'])}` lists its files", EXIT_NOT_FOUND, tool=TOOL)
    f = chosen[0]
    if len({x["url"] for x in chosen}) > 1:
        die(f"the portal gives several files the id {a.file!r}: open {_page(portal, s)}", EXIT_UPSTREAM, tool=TOOL)
    if not f["url"]:
        die(f"the portal gives no address for this file: open {_page(portal, s)}", EXIT_NOT_FOUND, tool=TOOL)
    if f["bytes"] and f["bytes"] > a.max_mb * 1_000_000:
        die(f"the file has {f['bytes'] / 1_000_000:.1f} MB by the portal, more than --max-mb {a.max_mb} (at most {MAX_MB})", EXIT_USAGE, tool=TOOL)
    address = _https(f["url"])
    if address != f["url"]:
        info(f"the portal gives an address without encryption; asked for {address} instead", tool=TOOL)
    info(f"{portal.name}: the portal names a file on {_host(address)}, at most {a.max_mb} MB are read", tool=TOOL)
    body, headers, final_url = _download(address, portal, a.max_mb)

    sent_as = headers.get("content-type", "").split(";")[0].strip()
    ending = _ending(body, f["format"], sent_as)
    if not ending:
        die(f"{final_url} is a web page and not a file, so nothing was saved: ask the user to open it", EXIT_UPSTREAM, tool=TOOL)
    if ending == ".xml" and re.search(rb"<(?:\w+:)?\w*capabilities[\s>]|<(?:\w+:)?(?:ServiceException|ExceptionReport)", body[:4096], re.I):
        die(f"{final_url} is a map service, which describes itself and sends no file: nothing was saved. The page of the set: {_page(portal, s)}", EXIT_UPSTREAM, tool=TOOL)
    if ending in (".json", ".xml") and re.search(r"\b(?:csv|xlsx?|ods|pdf|zip)\b", f["format"], re.I):
        die(f"the portal says that this file is {f['format']}, but {_host(final_url)} sent {ending[1:].upper()}, which is often an error message: nothing was saved. Its start: {_text(body[:200].decode('utf-8', 'replace'))}", EXIT_UPSTREAM, tool=TOOL)
    licence = f["licence"] or s["licence"]
    mark = hashlib.sha256(json.dumps([code, s["id"], f["file"]]).encode()).hexdigest()[:8]
    # No "id" here: `evidence` reads that field as the number of an act, and a stranger chose this one.
    write_artifact(
        a.out, f"{safe_filename(f'{code}_{s["name"]}', 80)}_{mark}{ending}", body, kind="data", source_url=final_url, retrieved_at=headers[RETRIEVED_AT], citation_url=_page(portal, s), version_or_as_of=local_day(headers[RETRIEVED_AT]),
        extra={
            "official": s["official"], "portal": code, "portal_host": _host(portal.api), "file_host": _host(final_url), "listed_url": f["url"], "dataset": f"{code}:{s['id']}", "title": s["title"], "publisher": s["publisher"], "licence": licence,
            "file_id": f["file"], "file_name": f["name"], "format_stated": f["format"], "sent_as": sent_as or NOT_STATED, "set_updated": s["updated"], "file_updated": f["updated"],
        },
    )
    info("this is data and no law. It is what the host sent today: the portal keeps no earlier versions", tool=TOOL)
    if licence == NOT_STATED:
        info("no licence is stated, which does not mean that the file is free to use: ask its publisher", tool=TOOL)
    if s["official"] is False:
        info("a private user, a company or an association published this set, not an authority: `fazan check` does not accept it as a source", tool=TOOL)
    info("a file can name private people: do not use it to look them up, and put no more of it in an answer than it needs", tool=TOOL)


def add_parser(top: Any) -> None:
    about = "Data sets in the open data portals of the EU and of countries: find one, see its files and licence, save one file. No law"
    care = " Files can hold personal data: do not use this to look up private people."
    group = top.add_parser("open-data", help=about, description=f"{about}.{care} For tables of US cities and states, `fazan law us-data` reads single rows.").add_subparsers(dest="cmd", required=True)
    codes = f"{', '.join(PORTALS)}; through the EU portal: {', '.join(THROUGH_EU)}"

    p = group.add_parser("portals", help="The portals, their addresses and their terms")
    p.set_defaults(fn=cmd_portals)

    p = group.add_parser("search", help="Find sets by words, in the language of the country")
    p.add_argument("query")
    p.add_argument("--in", dest="portal", action="append", required=True, metavar="PORTAL", help=f"{codes} (repeatable)")
    p.add_argument("--limit", type=int, default=10, help=f"Sets per portal (default 10, at most {MAX_SETS})")
    p.set_defaults(fn=cmd_search)

    p = group.add_parser("show", help="Publisher, licence, dates and files of one set")
    p.add_argument("portal", help=codes)
    p.add_argument("id", help="Id of the set, from `search`")
    p.set_defaults(fn=cmd_show)

    p = group.add_parser("get", help="Save one file of a set with a record of where it came from", description=f"Save one file of a set, as its host sends it. It is not run and not unpacked.{care}")
    p.add_argument("portal", help=codes)
    p.add_argument("id", help="Id of the set, from `search`")
    p.add_argument("file", help="Id of the file, from `show`")
    p.add_argument("--max-mb", type=int, default=50, help=f"Stop at this size (default 50, at most {MAX_MB})")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_get)
