"""Spanish sources beside the BOE: Constitutional Court (tc), Catalan official journal (dogc), data-protection agency (aepd).

Registered as `fazan law es ...` by fazan/law.py. A `text` command reads the one document it was asked for, at a slow pace, also
where robots.txt keeps crawlers out (robots.txt is about crawlers, and this is one reader asking for one document); nothing here harvests lists or passes human checks.
"""
from __future__ import annotations

import argparse
import json
import re
from typing import Any
from urllib.parse import quote, unquote, urljoin, urlsplit

import httpx
from lxml import etree

from fazan import _http, _law, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info, parse_json, safe_filename, write_artifact
from fazan._law import FRESH_S, pdf_text, save_document

TOOL = "law"


def _row(**fields: Any) -> None:
    print(json.dumps(fields, ensure_ascii=False), flush=True)


def _flat(node: Any) -> str:
    return " ".join(" ".join(node.itertext()).split())


def _require_robots(url: str, instead: str) -> None:
    if not sources._robots_allow(url):
        die(f"{urlsplit(url).hostname} asks programs not to read this address (robots.txt): {url}. {instead}", EXIT_UPSTREAM, tool=TOOL)


# ---------------- Tribunal Constitucional ----------------

TC_ROOT = "https://hj.tribunalconstitucional.es"
TC_SHOW = f"{TC_ROOT}/HJ/es/Resolucion/Show/"
# citation prefix: (name in the address, letter that ends the ECLI)
TC_KINDS = {"STC": ("SENTENCIA", ""), "ATC": ("AUTO", "A"), "DTC": ("DECLARACION", "D")}


def _tc_ref(text: str) -> tuple[str, int, int] | None:
    """(STC|ATC|DTC, number, year) of a citation or an ECLI."""
    text = " ".join(text.upper().split())
    m = re.fullmatch(r"ECLI:ES:TC:(\d{4}):(\d+)([AD]?)", text)
    if m:
        return next(k for k, (_, letter) in TC_KINDS.items() if letter == m[3]), int(m[2]), int(m[1])
    m = re.fullmatch(r"([SAD]TC) (\d+)/(\d{4})", text)
    return (m[1], int(m[2]), int(m[3])) if m else None


def _tc_heading_ref(heading: str) -> tuple[str, int, int] | None:
    """The same from the site's own headings, such as 'Pleno. SENTENCIA 17/2026, de 24 de febrero'. None for 'bis' numbers."""
    m = re.search(r"\b(SENTENCIA|AUTO|DECLARACI[OÓ]N) (\d+)/(\d{4})(?! ?bis)", heading, re.I)
    return ({"S": "STC", "A": "ATC", "D": "DTC"}[m[1][0].upper()], int(m[2]), int(m[3])) if m else None


def _tc_fetch(client: httpx.Client, method: str, path: str, **kw: Any) -> Any:
    _http.rate_limit(urlsplit(TC_ROOT).hostname or "", 1.0)
    try:
        r = client.request(method, TC_ROOT + path, **kw)
    except httpx.HTTPError as exc:
        die(_http.certificate_fault(exc, urlsplit(TC_ROOT).hostname or "") or f"Constitutional Court search failed: {type(exc).__name__}: {exc}", EXIT_UPSTREAM, tool=TOOL)
    doc = _law._html_doc(r.content, dict(r.headers)) if r.status_code == 200 else None
    if doc is None:
        die(f"Constitutional Court search HTTP {r.status_code}", EXIT_UPSTREAM, tool=TOOL)
    return doc


def _tc_rows(doc: Any) -> list[dict[str, Any]]:
    rows = []
    for item in doc.xpath('//ul[@id="resolution-list"]/li'):
        links = item.xpath('.//a[contains(@class,"resolucion-item")]')
        if not links:
            continue
        title = _flat(links[0])
        ref = _tc_heading_ref(title)
        site_id = links[0].get("href").rsplit("/", 1)[-1]
        cells = {_flat(tr[0]): _flat(tr[1]) for tr in item.xpath(".//tr") if len(tr) == 2}
        name = f"{ref[0]} {ref[1]}/{ref[2]}" if ref else site_id
        rows.append({
            "id": name,
            "ecli": f"ECLI:ES:TC:{ref[2]}:{ref[1]}{TC_KINDS[ref[0]][1]}" if ref else None,
            "title": title,
            "process": cells.get("Tipo de Proceso"),
            "about": cells.get("Síntesis Descriptiva"),
            "held": cells.get("Síntesis Analítica"),
            "citation_url": TC_SHOW + site_id,
            "fetch": f'fazan law es tc text "{name}"',
        })
    return rows


def cmd_tc_search(a: argparse.Namespace) -> None:
    days = [_law._check_date8(d, flag) for d, flag in ((a.frm, "--from"), (a.to, "--to"))]
    kinds = TC_KINDS if a.type == "all" else [a.type.upper()]
    form = {
        "TIPO_RESOLUCION": [TC_KINDS[k][0] for k in kinds],
        "TIPO_BUSQUEDA_LIBRE": "0",  # the whole text of the decision
        "BUSQUEDA_LIBRE": a.query,
        **{f: f"{d[6:]}/{d[4:6]}/{d[:4]}" for f, d in zip(("FECHA_DESDE", "FECHA_HASTA"), days) if d},
    }
    # The site keeps the result list in a session and rejects a form without the token of its own page.
    with _http.make_client() as client:
        token = _tc_fetch(client, "GET", "/HJ/es/Busqueda/Index").xpath('//input[@name="__RequestVerificationToken"]/@value')
        if not token:
            die("the Constitutional Court search form has changed: no form token", EXIT_UPSTREAM, tool=TOOL)
        doc = _tc_fetch(client, "POST", "/HJ/es/Busqueda/Buscar", data={**form, "__RequestVerificationToken": token[0]})
        text = _flat(doc)
        if "No se han encontrado resultados" in text:
            die(f"No Constitutional Court decision matched {a.query!r}", EXIT_NOT_FOUND, tool=TOOL)
        total = re.search(r"encontrado ([\d.]+) resultado", text)
        rows = _tc_rows(doc)
        if not total or not rows:
            die("the Constitutional Court answered with a page that is not a result list", EXIT_UPSTREAM, tool=TOOL)
        found, page = int(total[1].replace(".", "")), 1
        while len(rows) < min(found, a.limit):
            page += 1
            more = _tc_rows(_tc_fetch(client, "GET", f"/HJ/es/Resolucion/List?sortOrder=desc&page={page}"))
            if not more:
                break
            rows += more
    info(f"{found} decisions found, {min(len(rows), a.limit)} shown" + ("; fewer words, or one, can find other decisions" if " " in a.query.strip() else ""), tool=TOOL)
    for r in rows[: a.limit]:
        _row(**r)


def _tc_lines(doc: Any) -> list[str]:
    """The decision itself, without the technical sheet, extracts and indexes that the site's editors add."""
    lines = []
    for el in doc.xpath('//div[@id="complete_resolucion"]//*[self::h2 or self::h3 or self::h4 or self::h5 or self::p or self::li or self::tr]'):
        if el.xpath("ancestor::tr | ancestor::li[ancestor::div[@id='complete_resolucion']]"):
            continue  # already printed with its row or list item
        text = _flat(el)
        if text:
            lines.append(f"## {text}" if el.tag[0] == "h" else text)
    return lines


def cmd_tc_text(a: argparse.Namespace) -> None:
    ref = _tc_ref(a.id)
    if not ref and not re.fullmatch(r"\d+", a.id.strip()):
        die(f"{a.id!r} is not a decision: use \"STC 198/2012\", \"ATC 40/2020\", \"DTC 1/2004\", ECLI:ES:TC:2012:198 or the number in the site's address", EXIT_USAGE, tool=TOOL)
    url = TC_SHOW + (f"{TC_KINDS[ref[0]][0]}/{ref[2]}/{ref[1]}" if ref else a.id.strip())
    _require_robots(url, "Ask the user to open it")
    status, body, headers, final_url = cached_get(url, timeout=90.0, ttl_s=FRESH_S, min_interval_s=1.0, tool=TOOL)
    if status not in (200, 404):
        die(f"Constitutional Court HTTP {status} for {a.id}", EXIT_UPSTREAM, tool=TOOL)
    # An unknown number is answered with HTTP 200 and the search page.
    if status == 404 or "/Busqueda/" in final_url:
        die(f"the Constitutional Court has no decision {a.id}", EXIT_NOT_FOUND, tool=TOOL)
    doc = _law._html_doc(body, headers)
    lines = _tc_lines(doc) if doc is not None else []
    heads = doc.xpath('//li[@id="resolucion-identifier"]//h2') if doc is not None else []
    if not lines or not heads:
        die(f"the Constitutional Court answered with a page without a decision: {final_url}", EXIT_UPSTREAM, tool=TOOL)
    title = _flat(heads[0])
    # Extract ECLI strictly from the resolution header or technical sheet, never from body citations to other rulings.
    ecli_nodes = doc.xpath('//li[@id="resolucionECLI-identifier"] | //div[@id="ficha-tecnica"]')
    ecli_text = " ".join(_flat(n) for n in ecli_nodes)
    ecli = next(iter(re.findall(r"ECLI:ES:TC:\d{4}:\w+", ecli_text)), None)
    head_ref = _tc_heading_ref(title)
    ecli_ref = _tc_ref(ecli or "")
    if ecli_ref and head_ref and ecli_ref != head_ref:
        die(f"the page heading ({title}) disagrees with its ECLI ({ecli}): {final_url}", EXIT_UPSTREAM, tool=TOOL)
    shown = ecli_ref or head_ref
    if ref and shown != ref:
        die(f"the page is {ecli or title}, not {a.id}: {final_url}", EXIT_UPSTREAM, tool=TOOL)
    sheet = {_flat(tr[0]): tr[1] for tr in doc.xpath('//div[@id="ficha-tecnica"]//tr') if len(tr) == 2}
    boe = re.search(r"BOE-[A-Z]-\d{4}-\d+", " ".join(doc.xpath('//div[@id="ficha-tecnica"]//a/@href')))
    day = re.search(r"(\d{2})/(\d{2})/(\d{4})", _flat(sheet["Fecha de resolución"])) if "Fecha de resolución" in sheet else None
    decided = f"{day[3]}-{day[2]}-{day[1]}" if day else None
    name = f"{shown[0]} {shown[1]}/{shown[2]}" if shown else title
    md = (
        f"# {title}\n\n"
        f"- **Citation:** {name}\n"
        f"- **ECLI:** `{ecli}`\n"
        f"- **Date:** {decided or 'not shown'}\n"
        f"- **BOE:** {boe[0] if boe else 'not shown'}\n"
        f"- **Citation URL:** {url}\n"
        "- **Left out:** the site's technical sheet, summaries and indexes, which are not part of the decision\n"
        "\n---\n\n" + "\n\n".join(lines) + "\n"
    )
    write_artifact(
        a.out,
        safe_filename(f"{name if shown else 'TC ' + a.id}.md"),
        md,
        kind="judgment",
        source_url=final_url,
        retrieved_at=headers[RETRIEVED_AT],
        source_bytes=body,
        citation_url=url,
        version_or_as_of=decided,
        extra={"id": name, "jurisdiction": "es", "official": True, "ecli": ecli, "title": title, "boe_id": boe[0] if boe else None, "identity": "confirmed" if ecli else "unconfirmed", "format": "markdown_from_html"},
    )


# ---------------- official PDFs ----------------


def _save_pdf(a: argparse.Namespace, base: str, url: str, title: str, describe: Any, *, kind: str, min_interval_s: float) -> None:
    """Download an official PDF and save it with its text. describe(text) gives the fields to record."""
    status, body, headers, final_url = cached_get(
        url, headers={"Accept": "application/pdf"}, timeout=120.0, ttl_s=FRESH_S, min_interval_s=min_interval_s, tool=TOOL
    )
    if status in (404, 410):
        die(f"not found (HTTP {status}): {url}", EXIT_NOT_FOUND, tool=TOOL)
    if status != 200 or not body.strip():
        die(f"HTTP {status} or an empty answer for {url}", EXIT_UPSTREAM, tool=TOOL)
    text = pdf_text(body)
    fields = describe(text)
    issue = re.search(r"/utilsEADOP/PDF/(\d+)/", final_url)  # the portal can answer with a page of another gazette
    if issue and fields["identity"] == "unconfirmed" and issue[1] != str(fields.get("dogc")):
        die(f"the portal served a document of DOGC {issue[1]}, not of DOGC {fields.get('dogc')}, and its text does not name {title.split(',')[0]!r}: nothing was saved. Try the web page: {url.removesuffix('/pdf')}/html", EXIT_UPSTREAM, tool=TOOL)
    save_document(a.out, base, ".pdf", body, text, kind=kind, title=title, fields=fields, source_url=final_url, retrieved_at=headers[RETRIEVED_AT], citation_url=url)


# ---------------- Diari Oficial de la Generalitat de Catalunya ----------------

DOGC_API = "https://analisi.transparenciacatalunya.cat/resource/n6hn-rmy7.json"


def _dogc_query(params: dict[str, Any]) -> list[dict[str, Any]]:
    status, body, _, _ = cached_get(DOGC_API, params=params, headers={"Accept": "application/json"}, ttl_s=FRESH_S, min_interval_s=1.0, tool=TOOL)
    if status != 200:
        die(f"Catalan open data HTTP {status}: {body[:240].decode('utf-8', 'replace')}", EXIT_UPSTREAM, tool=TOOL)
    rows = parse_json(body, "Catalan open data", tool=TOOL)
    if not isinstance(rows, list):
        die("Catalan open data did not answer with a list", EXIT_UPSTREAM, tool=TOOL)
    return rows


DOGC_HOSTS = {"portaljuridic.gencat.cat", "portaldogc.gencat.cat"}


def _dogc_pdf(row: dict[str, Any], lang: str, *, required: bool = True) -> str | None:
    """Address of the PDF. The dataset's Spanish PDF field points to the RDF file, so its ending is set here."""
    url = (row.get("url_es_formato_pdf" if lang == "spa" else "format_pdf") or {}).get("url") or ""
    fixed, n = re.subn(r"/dof/\w+/\w+$", f"/dof/{lang}/pdf", url)
    parts = urlsplit(fixed)
    if not n or parts.scheme != "https" or parts.hostname not in DOGC_HOSTS:
        if not required:
            return None
        die(f"the open data gives no usable DOGC PDF address for {row.get('n_mero_de_control')}: {url!r}", EXIT_UPSTREAM, tool=TOOL)
    return fixed


def cmd_dogc_search(a: argparse.Namespace) -> None:
    rows = _dogc_query({"$q": a.query, "$order": "data_del_document DESC", "$limit": a.limit})
    if not rows:
        die(f"No Catalan act matched {a.query!r} (the open data holds laws, decree-laws, legislative decrees, decrees and orders): use words of the title or the number (\"16/2017\"), without a year alone", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows:
        control = r.get("n_mero_de_control")
        _row(
            id=control,
            type=r.get("rang_de_norma"),
            title=r.get("t_tol_de_la_norma"),
            title_es=r.get("t_tol_de_la_norma_es"),
            date=(r.get("data_del_document") or "")[:10],
            dogc=r.get("n_mero_de_diari"),
            published=(r.get("data_de_publicaci_del_diari") or "")[:10],
            status=r.get("vig_ncia_de_la_norma"),
            citation_url=(r.get("url_ltima_versi_format_html") or {}).get("url"),
            pdf_spa=_dogc_pdf(r, "spa", required=False),
            pdf_cat=_dogc_pdf(r, "cat", required=False),
            fetch=f'fazan law es dogc text "{control}"',
        )


def _dogc_wording(text: str) -> dict[str, Any]:
    """Which text the PDF holds. The portal may serve the original in Spanish and the consolidated text in Catalan."""
    head = " ".join(text[:1500].split())
    if not re.search(r"\bTEXTO? CONSOLI?DA[TD]O?\b", head):
        return {"wording": "as_published", "version_or_as_of": "as_published"}
    since = re.search(r"Vig[eè]ncia (\d{2})/(\d{2})/(\d{4})", head)
    return {"wording": "consolidated", "version_or_as_of": f"{since[3]}{since[2]}{since[1]}" if since else "consolidated"}


def cmd_dogc_text(a: argparse.Namespace) -> None:
    control = a.id.strip()
    if not re.fullmatch(r"[\w./-]+", control):
        die(f"{a.id!r} is not a control number: take the id from `fazan law es dogc search`", EXIT_USAGE, tool=TOOL)
    rows = _dogc_query({"$where": f"n_mero_de_control='{control}'", "$limit": 1})
    if not rows:
        die(f"the open data has no act {control}: take the id from `fazan law es dogc search`", EXIT_NOT_FOUND, tool=TOOL)
    r = rows[0]
    title = r.get("t_tol_de_la_norma_es" if a.lang == "spa" else "t_tol_de_la_norma") or control
    url = _dogc_pdf(r, a.lang)
    assert url is not None

    def describe(text: str) -> dict[str, Any]:
        lead = " ".join(title.split(",")[0].split()).casefold()
        named = bool(lead) and lead in " ".join(text[:3000].split()).casefold()
        return {
            "id": control,
            "jurisdiction": "es",
            "official": True,
            "lang": a.lang,
            "dogc": r.get("n_mero_de_diari"),
            "fecha_publicacion": (r.get("data_de_publicaci_del_diari") or "")[:10].replace("-", ""),
            "status_in_open_data": r.get("vig_ncia_de_la_norma"),
            # Nobody tells programs from when to when this wording applied, so `evidence` must not take it as dated law.
            "act_status": "unknown",
            "identity": "confirmed" if named else "unconfirmed",
            **_dogc_wording(text),
        }

    _save_pdf(a, safe_filename(f"DOGC_{control}_{a.lang}"), url, title, describe, kind="law", min_interval_s=1.0)


# ---------------- Agencia Española de Protección de Datos ----------------

AEPD_ROOT = "https://www.aepd.es"
AEPD_LIST = f"{AEPD_ROOT}/informes-y-resoluciones/resoluciones"


def _aepd_newest() -> list[dict[str, Any]]:
    """The newest resolutions: the first page of the list. The site's own full search answers programs with a block page after a few questions."""
    status, body, headers, _ = cached_get(AEPD_LIST, ttl_s=FRESH_S, min_interval_s=2.0, tool=TOOL)
    doc = _law._html_doc(body, headers) if status == 200 else None
    rows = []
    for item in doc.xpath('//article[contains(@class,"node--type-resolucion-reclamacion")]') if doc is not None else []:
        links = item.xpath('.//*[contains(@class,"field--name-fichero")]//a/@href')
        part = lambda name: _flat(found[0]) if (found := item.xpath(f'.//*[contains(@class,"field--name-{name}")]')) else ""  # noqa: B023, E731
        if links:
            published = item.xpath('.//*[contains(@class,"field--name-fecha-publicacion")]//time/@datetime')
            rows.append({"id": part("title"), "published": published[0][:10] if published else None, "about": part("body"), "url": urljoin(AEPD_ROOT, links[0])})
    if not rows:
        info(f"WARNING: AEPD's list of the newest resolutions could not be read (HTTP {status})", tool=TOOL)
    return rows


def _aepd_sitemap() -> list[dict[str, Any]]:
    status, body, _, _ = cached_get(f"{AEPD_ROOT}/sitemap.xml", ttl_s=86400, min_interval_s=2.0, tool=TOOL)
    try:
        root = etree.fromstring(body) if status == 200 else None
    except etree.XMLSyntaxError:
        root = None
    if root is None:
        die(f"AEPD's sitemap could not be read (HTTP {status})", EXIT_UPSTREAM, tool=TOOL)
    rows = {  # by address: the sitemap lists some files twice
        url: {"id": unquote(urlsplit(url).path).strip("/"), "changed": (entry.findtext("{*}lastmod") or "")[:10] or None, "url": url}
        for entry in root.iterfind("{*}url")
        if (url := (entry.findtext("{*}loc") or "").strip())
    }
    return list(rows.values())


def cmd_aepd_search(a: argparse.Namespace) -> None:
    words = sources._norm(a.query).split()
    if not words:
        die("give at least one word", EXIT_USAGE, tool=TOOL)
    newest, pages = _aepd_newest(), _aepd_sitemap()
    hits = [r for r in newest if set(words) <= set(sources._norm(f"{r['id']} {r['about']}").split())]
    named = [r for r in pages if all(w in sources._norm(r["id"]) for w in words)]
    named.sort(key=lambda r: r["changed"] or "", reverse=True)
    named.sort(key=lambda r: not r["url"].endswith(".pdf"))  # guides and documents first
    info(
        f"searched the addresses of {len(pages)} pages and guides, and the short extracts of the {len(newest)} newest resolutions, which often leave out who a case is about. AEPD blocks programs from its full search: "
        f"for older resolutions ask the user to open {AEPD_LIST}?search_api_fulltext={quote(a.query)}",
        tool=TOOL,
    )
    if not hits + named:
        die(f"nothing matched {a.query!r} there; this does not show that no resolution exists. The newest are {', '.join(r['id'] for r in newest) or 'unknown'}: `fazan law es aepd text <number>` reads one", EXIT_NOT_FOUND, tool=TOOL)
    for r in (hits + named)[: a.limit]:
        _row(**r, fetch=f"fazan law es aepd text {r['url']}" if r["url"].endswith(".pdf") else f"fazan sources get {r['url']}")


def _aepd_url(text: str) -> str | None:
    """Address of a resolution number (PS-00498-2025, PS/00498/2025) or of a PDF on AEPD's site."""
    text = text.strip()
    m = re.fullmatch(r"([A-Za-z]{2,4})[-/](\d{1,5})[-/](\d{4})", text)
    if m:
        return f"{AEPD_ROOT}/documento/{m[1].lower()}-{int(m[2]):05d}-{m[3]}.pdf"
    parts = urlsplit(text)
    return text if parts.scheme == "https" and parts.hostname == "www.aepd.es" and parts.path.endswith(".pdf") else None


def cmd_aepd_text(a: argparse.Namespace) -> None:
    url = _aepd_url(a.id)
    if not url:
        die(f"{a.id!r} is neither a resolution number (AI-00065-2025) nor a PDF on {AEPD_ROOT}; for a web page use `fazan sources get`", EXIT_USAGE, tool=TOOL)
    name = unquote(urlsplit(url).path).rsplit("/", 1)[-1].removesuffix(".pdf")

    def describe(text: str) -> dict[str, Any]:
        ref = re.match(r"([a-z]{2,4})-(\d{5})-(\d{4})", name, re.I)
        if not ref:
            return {"id": name}  # a guide has no number to check
        case = re.search(r"\bEXP\d{9}\b", text[:4000]) or re.search(r"\bEXP\d{9}\b", text)
        # A resolution often shows its case number only, not the number it is published under.
        named = re.search(rf"\b{ref[1]}[-/]0*{int(ref[2])}[-/]{ref[3]}\b", text[:3000], re.I)
        return {"id": name.upper(), "expediente": case[0] if case else None, "identity": "confirmed" if named else "unconfirmed"}

    _save_pdf(a, safe_filename(f"AEPD_{name}"), url, f"AEPD {name}", describe, kind="document", min_interval_s=2.0)


# ---------------- parser ----------------


def add_parser(top: Any) -> None:
    es = top.add_parser("es", help="Spain beside the BOE: Constitutional Court (tc), Catalan DOGC (dogc), data-protection agency (aepd)")
    body = es.add_subparsers(dest="body", required=True)

    tc = body.add_parser("tc", help="Tribunal Constitucional: judgments (STC), orders (ATC), declarations (DTC)").add_subparsers(dest="cmd", required=True)
    p = tc.add_parser("search", help="Search the whole text of the decisions, newest first")
    p.add_argument("query", help='Words, passed to the site as typed; their order changes the results, so also try single words')
    p.add_argument("--type", default="all", choices=["stc", "atc", "dtc", "all"])
    p.add_argument("--from", dest="frm", help="Decided on or after YYYYMMDD")
    p.add_argument("--to", help="Decided on or before YYYYMMDD")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_tc_search)
    p = tc.add_parser("text", help="Download one decision as Markdown")
    p.add_argument("id", help='"STC 198/2012", "ATC 40/2020", "DTC 1/2004", ECLI:ES:TC:2012:198, or the number in the site\'s address')
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_tc_text)

    dogc = body.add_parser("dogc", help="Catalan laws, decrees and orders in the DOGC (Generalitat open data)").add_subparsers(dest="cmd", required=True)
    p = dogc.add_parser("search", help="Search titles and numbers in Catalan or Spanish, newest first")
    p.add_argument("query", help='e.g. "16/2017" or "emergència climàtica"')
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_dogc_search)
    p = dogc.add_parser("text", help="Download the official PDF of one act and its text")
    p.add_argument("id", help="Control number from `fazan law es dogc search`, e.g. 17213111")
    p.add_argument("--lang", default="spa", choices=["spa", "cat"])
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_dogc_text)

    aepd = body.add_parser("aepd", help="Agencia Española de Protección de Datos: guides and resolutions").add_subparsers(dest="cmd", required=True)
    p = aepd.add_parser("search", help="Search the addresses of guides and pages, and the newest resolutions (not all resolutions)")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_aepd_search)
    p = aepd.add_parser("text", help="Download one guide or resolution PDF and its text")
    p.add_argument("id", help="Resolution number, e.g. PS-00498-2025, or the address of a PDF on www.aepd.es")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_aepd_text)
