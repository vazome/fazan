"""Data sets in the official open data portals of the EU, of countries and of some regions and cities: find one, see what it holds, and save one named file of it.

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

from fazan import sources, us_data
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, Stop, cached_get, cached_post_json, die, foreign_fault, info, safe_filename, write_artifact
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
IN_SHOW = "see `show`"  # the search of the portal does not tell it
WHAT_TABLE = "table"
ALL_ROWS = 50_000_000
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
    finder: str = ""  # address of its search, when that is on another host than `api`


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
    "no": Portal("Norway", "norway", "https://resource.api.fellesdatakatalog.digdir.no/v1", "https://data.norge.no/en/datasets/{id}", "", ("nb", "nn", "no", "en"), finder="https://search.api.fellesdatakatalog.digdir.no/search/datasets"),
    "se": Portal("Sweden", "sweden", "https://admin.dataportal.se/store", "https://www.dataportal.se/datasets/{id}", "", ("sv", "en")),
    "ua": Portal("Ukraine", "ckan", "https://data.gov.ua", "https://data.gov.ua/dataset/{name}", "", ("uk",)),
    "hk": Portal("Hong Kong, the entries in English", "ckan", "https://data.gov.hk/en-data", "https://data.gov.hk/en-data/dataset/{name}", "https://data.gov.hk/en/terms-and-conditions"),
    "cl": Portal("Chile", "ckan", "https://datos.gob.cl", "https://datos.gob.cl/dataset/{name}", "", ("es",)),
    "co": Portal("Colombia", "socrata", "https://www.datos.gov.co", "https://www.datos.gov.co/d/{id}", "https://herramientas.datos.gov.co/terminos", ("es",), finder="https://api.us.socrata.com/api/catalog/v1"),
    # It wants an account for its interfaces for programs (오픈 API), and none for the files, which are read here.
    "kr": Portal("South Korea, the sets with files", "korea", "https://www.data.go.kr", "https://www.data.go.kr/data/{id}/fileData.do", "https://www.data.go.kr/ugs/selectPortalPolicyView.do", ("ko",)),
    "uy": Portal("Uruguay", "ckan", "https://catalogodatos.gub.uy", "https://catalogodatos.gub.uy/dataset/{name}", "https://www.gub.uy/terminos-condiciones-uso", ("es",)),
    # Regions and cities: the code of the country, then the region as in ISO 3166-2, or the name of the city.
    "es-an": Portal("Spain, Andalusia", "ckan", "https://www.juntadeandalucia.es/datosabiertos/portal", "https://www.juntadeandalucia.es/datosabiertos/portal/dataset/{name}", "https://www.juntadeandalucia.es/informacion/legal.html", ("es",)),
    "es-ct": Portal("Spain, Catalonia", "socrata", "https://analisi.transparenciacatalunya.cat", "https://analisi.transparenciacatalunya.cat/d/{id}", "https://web.gencat.cat/es/generalitat/dades-indicadors/dades-obertes/llicencies", ("ca", "es"), finder="https://api.eu.socrata.com/api/catalog/v1"),
    "es-md": Portal("Spain, region of Madrid", "ckan", "https://datos.comunidad.madrid", "https://datos.comunidad.madrid/dataset/{name}", "https://www.comunidad.madrid/servicios/informacion-atencion-ciudadano/aviso-legal-privacidad", ("es",)),
    "es-barcelona": Portal("Spain, city of Barcelona", "ckan", "https://opendata-ajuntament.barcelona.cat/data", "https://opendata-ajuntament.barcelona.cat/data/en/dataset/{name}", "https://opendata-ajuntament.barcelona.cat/en/condicions-us", ("ca", "es", "en")),
    "es-madrid": Portal("Spain, city of Madrid", "ckan", "https://datos.madrid.es", "https://datos.madrid.es/dataset/{name}", "https://datos.madrid.es/pages/condiciones-de-uso", ("es",)),
    "ca-on": Portal("Canada, Ontario", "ckan", "https://data.ontario.ca", "https://data.ontario.ca/dataset/{name}", "https://www.ontario.ca/page/open-government-licence-ontario"),
    "ca-qc": Portal("Canada, Quebec", "ckan", "https://www.donneesquebec.ca/recherche", "https://www.donneesquebec.ca/recherche/dataset/{name}", "https://www.donneesquebec.ca/licence/", ("fr",)),
    "au-nsw": Portal("Australia, New South Wales", "ckan", "https://data.nsw.gov.au/data", "https://data.nsw.gov.au/data/dataset/{name}", "https://www.nsw.gov.au/copyright"),
    "au-qld": Portal("Australia, Queensland", "ckan", "https://www.data.qld.gov.au", "https://www.data.qld.gov.au/dataset/{name}", "https://www.qld.gov.au/legal/copyright"),
    "au-vic": Portal("Australia, Victoria", "ckan", "https://discover.data.vic.gov.au", "https://discover.data.vic.gov.au/dataset/{name}", "https://www.data.vic.gov.au/copyright"),
    # Brazil's own portal, dados.gov.br, wants an account. These are of single authorities, and their robots.txt asks for ten seconds.
    "br-stj": Portal("Brazil, Superior Court of Justice (STJ)", "ckan", "https://dadosabertos.web.stj.jus.br", "https://dadosabertos.web.stj.jus.br/dataset/{name}", "https://bdjur.stj.jus.br/handle/2011/179190", ("pt",), pause=10.0),
    "br-mg": Portal("Brazil, Minas Gerais", "ckan", "https://dados.mg.gov.br", "https://dados.mg.gov.br/dataset/{name}", "https://dados.mg.gov.br/about", ("pt",), pause=10.0),
    "br-saopaulo": Portal("Brazil, city of São Paulo", "ckan", "https://dados.prefeitura.sp.gov.br", "https://dados.prefeitura.sp.gov.br/dataset/{name}", "", ("pt",), pause=10.0),
    # its robots.txt asks for ten seconds between two requests
    "us": Portal("United States", "us", "https://catalog.data.gov/api/v1", "https://catalog.data.gov/dataset/{id}", "https://data.gov/privacy-policy/", pause=10.0),
}
# Countries whose own portal is not read here. The EU portal collects their sets, and can be limited to them.
THROUGH_EU = {
    "al": "Albania", "be": "Belgium", "bg": "Bulgaria", "cy": "Cyprus", "cz": "Czechia", "ee": "Estonia", "es": "Spain", "gr": "Greece", "hr": "Croatia", "hu": "Hungary", "is": "Iceland", "li": "Liechtenstein",
    "lt": "Lithuania", "lv": "Latvia", "md": "Moldova", "me": "Montenegro", "mt": "Malta", "pl": "Poland", "ro": "Romania", "rs": "Serbia", "si": "Slovenia", "sk": "Slovakia",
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


def _ask(portal: Portal, path: str, params: dict[str, str] | None, *, ttl_s: int = FRESH_S, question: Any = None, web_page: bool = False) -> tuple[int, Any]:
    """(status, JSON or None). Anything but a clear answer or a clear 404 ends the run: an error page must not look like no result.

    path can be a whole address, of the finder of the portal. question is sent as JSON, to a portal that wants it so. web_page: the answer is a page, given back as text."""
    url = path if path == portal.finder else f"{portal.api}/{path}"
    where = _host(url)
    how: dict[str, Any] = {"headers": {"Accept": "text/html" if web_page else "application/json"}, "ttl_s": ttl_s, "min_interval_s": portal.pause, "tool": TOOL}
    status, body, _, final_url = cached_get(url, params=params, largest=MAX_ANSWER, **how) if question is None else cached_post_json(url, question, **how)
    if _host(final_url) != where:
        die(f"{where} sent us on to {final_url}, so its answer was not used", EXIT_UPSTREAM, tool=TOOL)
    if status not in (200, 404):
        die(f"{where} answered HTTP {status}: this says nothing about what the portal holds", EXIT_UPSTREAM, tool=TOOL)
    if web_page:
        return status, body.decode("utf-8", "replace")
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
    access = _text(r.get("access_level"))  # Ontario also lists sets that nobody may have yet
    return {
        "id": _text(r.get("id")), "name": _text(r.get("name")), "title": _text(r.get("title"), portal.langs) or _text(r.get("title_translated"), portal.langs) or _text(r.get("name")),
        "publisher": _first(_text(given.get("name"), portal.langs) if isinstance(given, dict) else _text(given), _text(extras.get("publisher_name")), _text(r.get("holder_name")), _text(body.get("title"), portal.langs)),
        "official": None, "updated": _first(_day(r.get("modified")), _day(r.get("last_modified")), _day(r.get("updated")), _day(extras.get("dcat_modified")), _day(extras.get("modified"))),
        "published": _first(_day(r.get("issued")), _day(r.get("date_published")), _day(r.get("date_released")), _day(extras.get("dcat_issued")), _day(extras.get("issued"))), "entry_changed": _day(r.get("metadata_modified")),
        "period": f"{start or '?'} to {end or '?'}" if start or end else "", "about": _text(r.get("notes_translated"), portal.langs) or _text(r.get("notes"), portal.langs) or _text(r.get("description"), portal.langs),
        "licence": _licences(_licence(r.get("license_title") or r.get("license_id"), r.get("license_url")), files), "files": files, "access": "" if access == "open" else access,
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


# Norway. The search gives neither files nor licences, so a row of a search sends to `show` for them.


def _norway_set(portal: Portal, r: dict[str, Any], files: list[dict[str, Any]] | None) -> dict[str, Any]:
    time = next(iter(_dicts(r.get("temporal"))), {})
    start, end = _day(time.get("startDate")), _day(time.get("endDate"))
    body, access = _dict(r.get("publisher") or r.get("organization")), _text(_dict(r.get("accessRights")).get("code"))
    return {
        "id": _text(r.get("id")), "name": _text(r.get("id")), "title": _text(r.get("title"), portal.langs), "publisher": _first(_text(body.get("prefLabel"), portal.langs), _text(body.get("title"), portal.langs), _text(body.get("name"))),
        "official": None, "updated": _first(_day(r.get("modified"))), "published": _first(_day(r.get("issued"))), "entry_changed": _day(_dict(r.get("harvest")).get("modified")), "period": f"{start or '?'} to {end or '?'}" if start or end else "",
        "about": _text(r.get("description"), portal.langs), "licence": _licences("", files) if files is not None else IN_SHOW, "files": files, "access": "" if access == "PUBLIC" else access,
    }


def _norway_file(portal: Portal, f: dict[str, Any]) -> dict[str, Any]:
    kinds = _dicts(f.get("fdkFormat"))
    licence = next(iter(_dicts(f.get("license"))), {})
    return _file(
        portal, own_id="", name=_text(f.get("title"), portal.langs) or _text(f.get("description"), portal.langs)[:100], kind=next((_text(k.get("name") or k.get("code")) for k in kinds), ""),
        address=f.get("downloadURL") or f.get("accessURL"), licence=_licence(_text(licence.get("prefLabel"), portal.langs) or licence.get("uri"), licence.get("uri")),
    )


def _norway_search(portal: Portal, words: str, limit: int, country: str, ttl_s: int) -> Found:
    status, data = _ask(portal, portal.finder, None, ttl_s=ttl_s, question={"query": words, "pagination": {"size": limit, "page": 0}})
    if status != 200:
        _broken(portal, "HTTP 404 for a search")
    return _found(portal, _dict(_dict(data).get("page")).get("totalElements"), _dict(data).get("hits"), limit, lambda p, r: _norway_set(p, r, None))


def _norway_one(portal: Portal, set_id: str) -> dict[str, Any] | None:
    status, data = _ask(portal, f"datasets/{quote(set_id, safe='')}", None)
    if status == 404 and data == "" and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", set_id):  # a real id gets an empty 404
        return None
    if status != 200 or not isinstance(data, dict):
        _broken(portal, f"HTTP {status} for the set")
    return _norway_set(portal, data, [_norway_file(portal, f) for f in _dicts(data.get("distribution"))])


# Sweden. The portal answers with RDF: {address of a thing: {address of a property: [values]}}.
_DCT, _DCAT, _RDF_TYPE = "http://purl.org/dc/terms/", "http://www.w3.org/ns/dcat#", "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"


def _rdf(thing: dict[str, Any], prop: str, langs: tuple[str, ...] = ()) -> str:
    """The first value of a property, or the one in the first of these languages."""
    values = [v for v in _dicts(thing.get(prop)) if isinstance(v.get("value"), str)]
    return next((v["value"] for v in sorted(values, key=lambda v: langs.index(v["lang"]) if v.get("lang") in langs else len(langs))), "")


def _things(graph: Any, kind: str) -> list[str]:
    return [k for k, v in _dict(graph).items() if any(t.get("value") == kind for t in _dicts(_dict(v).get(_RDF_TYPE)))]


def _swedish_set(portal: Portal, own_id: str, graph: dict[str, Any], files: list[dict[str, Any]] | None) -> dict[str, Any]:
    about = _things(graph, f"{_DCAT}Dataset")
    if len(about) != 1:
        _broken(portal, f"{len(about)} data sets in one entry")
    r = _dict(graph[about[0]])
    body = _dict(graph.get(_rdf(r, f"{_DCT}publisher")))
    access = _short(_rdf(r, f"{_DCT}accessRights"))
    own = _rdf(r, f"{_DCT}license")
    return {
        "id": own_id, "name": own_id, "title": _text(_rdf(r, f"{_DCT}title", portal.langs)), "publisher": _first(_text(_rdf(body, "http://xmlns.com/foaf/0.1/name", portal.langs))), "official": None,
        "updated": _first(_day(_rdf(r, f"{_DCT}modified"))), "published": _first(_day(_rdf(r, f"{_DCT}issued"))), "entry_changed": "", "period": "", "about": _text(_rdf(r, f"{_DCT}description", portal.langs)),
        "licence": own or (_licences("", files) if files is not None else IN_SHOW), "files": files, "access": "" if access == "PUBLIC" else access,
    }


def _swedish_search(portal: Portal, words: str, limit: int, country: str, ttl_s: int) -> Found:
    terms = [f'"{phrase or word}"' for phrase, word in re.findall(r'"([^"]*)"|([^\s"]+)', words) if re.search(r"\w", phrase or word)]
    asked = " AND ".join([r"rdfType:http\://www.w3.org/ns/dcat#Dataset", "public:true", *(f"(title:{t} OR description:{t} OR tag.literal:{t})" for t in terms)])
    status, data = _ask(portal, "search", {"type": "solr", "query": asked, "limit": str(limit)}, ttl_s=ttl_s)
    rows = _dict(_dict(data).get("resource")).get("children")
    if status != 200:
        _broken(portal, "HTTP 404 for a search")

    # A row names its publisher only by an address. One more question gives their names.
    graphs = [_dict(r.get("metadata")) for r in _dicts(rows)]
    bodies = sorted({_rdf(_dict(g[k]), f"{_DCT}publisher") for g in graphs for k in _things(g, f"{_DCAT}Dataset")} - {""})
    bodies = [b for b in bodies if re.fullmatch(r"https?://[^\s\"\\]+", b)]
    named: dict[str, Any] = {}
    if bodies:
        status, told = _ask(portal, "search", {"type": "solr", "query": "public:true AND resource:(" + " OR ".join(f'"{b}"' for b in bodies) + ")", "limit": "100"}, ttl_s=ttl_s)
        for row in _dicts(_dict(_dict(told).get("resource")).get("children")) if status == 200 else []:
            named |= {k: v for k, v in _dict(row.get("metadata")).items() if k in bodies}
    return _found(portal, _dict(data).get("results"), rows, limit, lambda p, r: _swedish_set(p, f"{_text(r.get('contextId'))}_{_text(r.get('entryId'))}", {**named, **_dict(r.get("metadata"))}, None))


def _swedish_one(portal: Portal, set_id: str) -> dict[str, Any] | None:
    if not (m := re.fullmatch(r"(\d{1,9})_(\d{1,9})", set_id)):
        die(f"{set_id!r} is not the id of a set in Sweden's portal: it looks like 91_139657", EXIT_USAGE, tool=TOOL)
    status, data = _ask(portal, f"{m[1]}/metadata/{m[2]}", {"recursive": "dcat", "format": "application/rdf+json"})  # type: ignore[index]
    if status == 404 and "No entry with id" in _text(_dict(data).get("error")):
        return None
    if status != 200 or not isinstance(data, dict):
        _broken(portal, f"HTTP {status} for the set")
    files = []
    for key in _things(data, f"{_DCAT}Distribution"):
        f = _dict(data[key])
        files.append(_file(
            portal, own_id="", name=_text(_rdf(f, f"{_DCT}title", portal.langs)) or _text(_rdf(f, f"{_DCT}description", portal.langs))[:100], kind=_short(_rdf(f, f"{_DCT}format")) or _short(_rdf(f, f"{_DCAT}mediaType")),
            address=_rdf(f, f"{_DCAT}downloadURL") or _rdf(f, f"{_DCAT}accessURL"), size=_rdf(f, f"{_DCAT}byteSize"), updated=_rdf(f, f"{_DCT}modified"), licence=_licence(_rdf(f, f"{_DCT}license")),
        ))
    return _swedish_set(portal, set_id, data, files)


# Socrata, the program behind the portals of `fazan law us-data`, whose reader says what a set is


def _socrata_set(portal: Portal, about: dict[str, Any], published: str = "") -> dict[str, Any]:
    files = []
    if about["what"] == WHAT_TABLE:
        # Without a limit the portal sends the first thousand rows and does not say that there are more.
        files = [_file(portal, own_id="csv", name="All rows of the table", kind="CSV", address=f"resource/{about['id']}.csv?$limit={ALL_ROWS}", updated=about["updated"])]
    return {
        "id": about["id"], "name": about["id"], "title": about["title"], "publisher": about["publisher"], "official": about["official"], "updated": _first(_day(about["updated"])), "published": published or NOT_STATED, "entry_changed": "", "period": "",
        "about": about.get("description", ""), "licence": NOT_STATED if about["licence"].lower() in (NOT_STATED, "see terms of use") else about["licence"], "files": files, "what": "" if files else about["what"],
    }


def _socrata_search(portal: Portal, words: str, limit: int, country: str, ttl_s: int) -> Found:
    host = _host(portal.api)
    status, data = _ask(portal, portal.finder, {"domains": host, "search_context": host, "q": words, "limit": str(limit)}, ttl_s=ttl_s)
    rows = _dict(data).get("results")
    if status != 200:
        _broken(portal, "HTTP 404 for a search")

    def one(portal: Portal, r: dict[str, Any]) -> dict[str, Any]:
        about, more = _dict(r.get("resource")), _dict(r.get("metadata"))
        if more.get("domain") != host:
            _broken(portal, "a set of another portal")
        kind = _text(about.get("type"))
        return _socrata_set(portal, {
            "id": _text(about.get("id")), "title": _text(about.get("name")), "what": us_data.WHAT.get(kind, kind), "publisher": _first(_text(about.get("attribution"))), "official": us_data._made_by(about.get("provenance")),
            "updated": _text(about.get("data_updated_at")), "licence": us_data._licence(more.get("license")),
        })

    return _found(portal, _dict(data).get("resultSetSize"), rows, limit, one)


def _socrata_one(portal: Portal, set_id: str) -> dict[str, Any] | None:
    about = us_data._about(_host(portal.api), set_id)
    return _socrata_set(portal, {**about, "what": about["what"] if about["what"] != WHAT_TABLE or about["has_rows"] else "table without rows to ask for"})


# South Korea. The portal has no search for programs without an account, so its pages for people are read: they need none.


def _korean_search(portal: Portal, words: str, limit: int, country: str, ttl_s: int) -> Found:
    status, page = _ask(portal, "tcs/dss/selectDataSetList.do", {"dType": "FILE", "keyword": words, "perPage": str(limit), "currentPage": "1"}, ttl_s=ttl_s, web_page=True)
    asked = {name: html.unescape(value) for name, value in re.findall(r'<input[^>]*\sid="detail-search-form-(keyword|d-type)"[^>]*\svalue="([^"]*)"', page)}
    total = re.search(r"파일데이터\s*<span>\s*\(([\d,]+)건\)", page)
    if status != 200 or not total or asked != {"keyword": words, "d-type": "FILE"}:
        _broken(portal, "no list of sets for these words")
    rows = []
    for part in page.split('<div class="apply-result-item">')[1:]:
        link = re.search(r'<a href="/data/(\d+)/fileData\.do">(.*?)</a>', part, re.S)
        if not link:
            if "검색 결과가 없습니다" in part:  # "no results", which has to agree with the number
                continue
            _broken(portal, "a set without its address")
        told = {_text(k): _text(v) for k, v in re.findall(r"<strong>(.*?)</strong>(.*?)</li>", part, re.S)}
        # The words that were found stand in marks, also inside of a word.
        rows.append({"id": link[1], "title": re.sub(r"</?em>", "", link[2]), "publisher": told.get("제공기관")})  # type: ignore[index]
    return _found(portal, int(total[1].replace(",", "")), rows, limit, lambda p, r: _korean_set(p, r, None))  # type: ignore[index]


def _korean_set(portal: Portal, r: dict[str, Any], files: list[dict[str, Any]] | None) -> dict[str, Any]:
    # The day of change is one of the entry: a set with figures up to 2020 can have one of 2025.
    return {
        "id": _text(r.get("id")), "name": _text(r.get("id")), "title": _text(r.get("title")), "publisher": _first(_text(r.get("publisher"))), "official": None, "updated": NOT_STATED, "published": _first(_day(r.get("published"))),
        "entry_changed": _day(r.get("changed")), "period": "", "about": _text(r.get("about")), "licence": IN_SHOW if files is None else _licences(r["licence"], files), "files": files,
    }


def _korean_one(portal: Portal, set_id: str) -> dict[str, Any] | None:
    if not re.fullmatch(r"[0-9]{1,12}", set_id):
        die(f"{set_id!r} is not the id of a set in South Korea's portal: it looks like 15100054", EXIT_USAGE, tool=TOOL)
    status, page = _ask(portal, f"data/{set_id}/fileData.do", None, web_page=True)
    if status == 404 and "요청하신 페이지를 찾을 수 없습니다" in page:
        return None
    try:
        told = _dict(json.loads(re.search(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S)[1], strict=False))  # type: ignore[index]
    except (TypeError, ValueError):
        told = {}
    if status != 200 or told.get("@type") != "Dataset":
        _broken(portal, f"HTTP {status} for the set")
    name, kind, licence = _text(told.get("alternateName")) or _text(told.get("name")), _text(told.get("encodingFormat")), _dict(told.get("license"))
    files = []
    for part, store, number in dict.fromkeys(re.findall(rf"fn_fileDataDown\(\s*'{set_id}',\s*'([^']+)',\s*'([^']*)',\s*'(\d*)'", page)):
        address = f"{_KOREAN_FILE}?publicDataPk={set_id}&publicDataDetailPk={quote(part, safe=':')}&atchFileId={quote(store, safe='')}&fileDetailSn={number}&publicDataTyCode=PR0051"
        files.append(_file(portal, own_id=part, name=name, kind=kind, address=address))
    if not files and "fn_fileDataGoLink(" in page:  # the file, or the page that has it, is with the authority
        link = re.search(r"<(?:strong|th)[^>]*>\s*URL\s*</(?:strong|th)>.*?(https?://[^\s<\"']+)", page, re.S)
        files.append(_file(portal, own_id="", name=name, kind=kind, address=html.unescape(html.unescape(link[1])) if link else ""))
    if not files:
        _broken(portal, "a set without a file")
    return _korean_set(portal, {
        "id": _text(told.get("identifier")), "title": told.get("name"), "publisher": _dict(told.get("creator")).get("name"), "published": told.get("datePublished"), "changed": told.get("dateModified"),
        "about": told.get("description"), "licence": _licence(licence.get("name"), licence.get("url")),
    }, files)


_KOREAN_FILE = "tcs/dss/selectFileDataDownload.do"


def _korean_address(portal: Portal, url: str) -> str:
    """Where the file of a set is today. The page of the portal asks these two questions too, before it sends a file."""
    if not url.startswith(f"{portal.api}/{_KOREAN_FILE}?"):
        return url
    status, data = _ask(portal, url.removeprefix(f"{portal.api}/"), None, ttl_s=0)
    store, number = _text(_dict(data).get("atchFileId")), _text(_dict(data).get("fileDetailSn"))
    if status != 200 or _dict(data).get("status") is not True or not re.fullmatch(r"\w+", store) or not re.fullmatch(r"\d+", number):
        _broken(portal, "no file for this set")
    # After many files the portal wants to see a person. Its answer is asked for each time, and nothing but a clear no goes on.
    status, body, _, _ = cached_get(
        f"{portal.api}/cmm/cmm/check-limit.json", body=f"atchFileId={store}&fileDetailSn={number}".encode(), headers={"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"}, min_interval_s=portal.pause, tool=TOOL,
    )
    try:
        free = status == 200 and _dict(json.loads(body)).get("needCaptcha") is False
    except ValueError:
        free = False
    if not free:
        die(f"{_host(portal.api)} wants a check for people before it sends more files, or did not say that it wants none: nothing was saved. Ask the user to open the page of the set", EXIT_UPSTREAM, tool=TOOL)
    return f"{portal.api}/cmm/cmm/fileDownload.do?atchFileId={store}&fileDetailSn={number}"


READERS = {
    "ckan": (_ckan_search, _ckan_one), "udata": (_udata_search, _udata_one), "hub": (_hub_search, _hub_one), "us": (_us_search, _us_one),
    "norway": (_norway_search, _norway_one), "sweden": (_swedish_search, _swedish_one), "socrata": (_socrata_search, _socrata_one),
    "korea": (_korean_search, _korean_one),
}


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
    row |= {k: s[k] for k in ("title_by_machine", "country", "from_portal", "access", "what") if s.get(k)}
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
            told = {} if s["files"] is None else {"files": len(s["files"]), "formats": sorted({f["format"] for f in s["files"]} - {NOT_STATED})[:10]}
            _row(**_head(code, portal, s), **told, matches=found.total, fetch=f"fazan law open-data show {code} {_quoted(s['id'])}")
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
        raise AssertionError("unreachable")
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
    files = [f for f in s["files"] if all(w in f["name"].casefold() for w in a.named.casefold().split())]
    if a.named:
        info(f"{len(files)} of {len(s['files'])} files have {a.named!r} in their name", tool=TOOL)
    for f in files[:MAX_FILES]:
        fault = foreign_fault(_https(f["url"])) if f["url"] else "the portal gives no address"
        _row(**{**f, "licence": f["licence"] or s["licence"]}, host=_host(f["url"]) or NOT_STATED, **({"not_opened": fault} if fault else {"fetch": f"fazan law open-data get {code} {_quoted(s['id'])} {_quoted(f['file'])}"}))
    if len(files) > MAX_FILES:
        info(f"{len(files) - MAX_FILES} more files are not shown: choose with --named, or see {_page(portal, s)}", tool=TOOL)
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
    if portal.reader == "korea":
        address = _korean_address(portal, address)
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
    try:
        body.decode("utf-8" if ending in (".csv", ".txt", ".json", ".xml") else "latin-1")
    except UnicodeDecodeError:
        info("the letters of this file are not stored as UTF-8 but in an older way of the country: open it with that. `fazan check` finds only its figures and plain Latin letters", tool=TOOL)
    info("this is data and no law. It is what the host sent today: most portals keep no earlier versions", tool=TOOL)
    if licence == NOT_STATED:
        info("no licence is stated, which does not mean that the file is free to use: ask its publisher", tool=TOOL)
    if s["official"] is False:
        info("a private user, a company or an association published this set, not an authority: `fazan check` does not accept it as a source", tool=TOOL)
    info("a file can name private people: do not use it to look them up, and put no more of it in an answer than it needs", tool=TOOL)


def add_parser(top: Any) -> None:
    about = "Data sets in the open data portals of the EU, of countries and of some regions and cities: find one, see its files and licence, save one file. No law"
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
    p.add_argument("--named", default="", metavar="WORDS", help=f"Only files with all these words in their name, for a set with many files (at most {MAX_FILES} are shown)")
    p.set_defaults(fn=cmd_show)

    p = group.add_parser("get", help="Save one file of a set with a record of where it came from", description=f"Save one file of a set, as its host sends it. It is not run and not unpacked.{care}")
    p.add_argument("portal", help=codes)
    p.add_argument("id", help="Id of the set, from `search`")
    p.add_argument("file", help="Id of the file, from `show`")
    p.add_argument("--max-mb", type=int, default=50, help=f"Stop at this size (default 50, at most {MAX_MB})")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_get)
