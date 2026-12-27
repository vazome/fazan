"""HUDOC: the European Court of Human Rights, and its side databases for the CPT, executed judgments and the Social Charter."""
from __future__ import annotations

import argparse
import json
import re
from typing import Any
from urllib.parse import quote

from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info, parse_json, safe_filename, write_artifact
from fazan._law import CREDITS, FRESH_S, MONTHS, TOOL, _html_doc, _numbers, _warn_identity, pdf_text, save_document

HUDOC_SEARCH = "https://hudoc.echr.coe.int/app/query/results"
HUDOC_BODY = "https://hudoc.echr.coe.int/app/conversion/docx/html/body"
HUDOC_RESPONDENT_ALIASES = {
    "SPAIN": "ESP", "ESPAÑA": "ESP", "FRANCE": "FRA", "GERMANY": "DEU",
    "ITALY": "ITA", "GREECE": "GRC", "PORTUGAL": "PRT", "NETHERLANDS": "NLD",
    "BELGIUM": "BEL", "SWEDEN": "SWE", "AUSTRIA": "AUT", "SWITZERLAND": "CHE",
    "POLAND": "POL", "HUNGARY": "HUN", "UK": "GBR", "UNITED KINGDOM": "GBR",
    "TURKEY": "TUR", "TÜRKIYE": "TUR", "RUSSIA": "RUS", "UKRAINE": "UKR",
    "LITHUANIA": "LTU", "LATVIA": "LVA", "IRELAND": "IRL", "DENMARK": "DNK",
    "NORWAY": "NOR", "FINLAND": "FIN", "ROMANIA": "ROU", "BULGARIA": "BGR",
    "CROATIA": "HRV", "CYPRUS": "CYP", "MALTA": "MLT", "ALBANIA": "ALB", "ANDORRA": "AND",
    "ARMENIA": "ARM", "AZERBAIJAN": "AZE", "BOSNIA AND HERZEGOVINA": "BIH", "CZECH REPUBLIC": "CZE",
    "CZECHIA": "CZE", "ESTONIA": "EST", "GEORGIA": "GEO", "ICELAND": "ISL", "LIECHTENSTEIN": "LIE",
    "LUXEMBOURG": "LUX", "MOLDOVA": "MDA", "MONACO": "MCO", "MONTENEGRO": "MNE", "NORTH MACEDONIA": "MKD",
    "SAN MARINO": "SMR", "SERBIA": "SRB", "SLOVAK REPUBLIC": "SVK", "SLOVAKIA": "SVK", "SLOVENIA": "SVN",
    "BELGIQUE": "BEL", "SUISSE": "CHE", "ITALIE": "ITA", "ESPAGNE": "ESP", "ROUMANIE": "ROU",
}


# The databases beside the Court's: (address, library, fields that name a document).
HUDOC_SITES = {
    "cpt": ("https://hudoc.cpt.coe.int", "CPT", ("cptdocumentid", "cpttitle", "cptdocumentdate", "languageisocode")),
    "exec": ("https://hudoc.exec.coe.int", "EXEC", ("execidentifier", "exectitle", "execdocumenttypecollection", "execlanguage")),
    "esc": ("https://hudoc.esc.coe.int", "ESC", ("escdcidentifier", "esctitle", "escdatedec", "escpublicationdate", "escstateparty", "esccomplnum", "escarticle", "escdecisiontype", "escdctype", "escdclanguage")),
}
# Fields needed to download a document: (its id, id of the stored file, type of the stored file, title, ...).
HUDOC_STORE = {
    "exec": ("execidentifier", "execcontentstoreid", "execcontentstoretype", "exectitle"),
    "esc": ("escdcidentifier", "esccontentstoreid", "esccontentstoretype", "esctitle", "esccomplnum", "escdatedec", "escpublicationdate"),
}


def _block_text(el: Any) -> str:
    """Text of an HTML block without inserting spaces between inline tags, keeping <br> as a word break."""
    parts: list[str] = []

    def walk(node: Any) -> None:
        if not isinstance(node.tag, str):
            return
        if node is not el and node.tag.lower() == "br":
            parts.append(" ")
        if node.text:
            parts.append(node.text)
        for child in node:
            walk(child)
            if child.tail:
                parts.append(child.tail)

    walk(el)
    return " ".join("".join(parts).split())


def _hudoc_esc_term(value: str) -> str:
    return value.replace("\\", "").replace('"', "").strip()


def _hudoc_query_terms(query: str) -> list[str]:
    """Turn user query into HUDOC Lucene terms: preserve explicit quoted phrases and AND-split unquoted words."""
    terms: list[str] = []
    for quoted, bare in re.findall(r'"([^"]+)"|([^\s"]+)', query):
        if quoted:
            clean = _hudoc_esc_term(" ".join(quoted.split()))
            if clean:
                terms.append(f'"{clean}"')
        elif bare:
            clean = _hudoc_esc_term(bare.strip(".,;:!?()[]"))
            if len(clean) >= 2 or clean.isdigit():
                terms.append(f'"{clean}"')
    return terms or [f'"{_hudoc_esc_term(query)}"']


def _hudoc_site_search(a: argparse.Namespace) -> None:
    """Reports of the anti-torture committee, papers on how states carry out judgments, or the European Social Charter."""
    root, library, fields = HUDOC_SITES[a.site]
    terms = [f"contentsitename:{library}", *_hudoc_query_terms(a.query)]
    if a.site == "esc":
        if a.lang.upper() != "ALL":
            lang = _hudoc_esc_term(a.lang.upper())
            if not re.fullmatch(r"[A-Z]{3}", lang):
                die(f"Invalid --lang {a.lang!r}: expected ENG, FRE, SPA or ALL", EXIT_USAGE, tool=TOOL)
            terms.append(f'escdclanguage:"{lang}"')
        if a.respondent:
            state = _hudoc_esc_term(a.respondent.upper())
            state = HUDOC_RESPONDENT_ALIASES.get(state, state)
            if not re.fullmatch(r"[A-Z]{2,3}", state):
                die(f"Invalid --respondent {a.respondent!r}: expected country name or ISO3 code such as ESP", EXIT_USAGE, tool=TOOL)
            terms.append(f'escstateparty:"{state}"')
    elif a.respondent or a.lang.upper() not in ("ENG", "ALL"):
        info(f"--respondent and --lang do not work with --site {a.site}: put the country in the words", tool=TOOL)
    query_str = " AND ".join(terms)
    status, body, _, _ = cached_get(
        f"{root}/app/query/results",
        params={"query": query_str, "select": ",".join(fields), "sort": "", "start": 0, "length": min(500, a.limit * 10)},
        headers={"Accept": "application/json"},
        ttl_s=FRESH_S,
        min_interval_s=0.5,
        tool=TOOL,
    )
    if status != 200:
        die(f"{root} HTTP {status}", EXIT_UPSTREAM, tool=TOOL)
    found: dict[str, dict[str, Any]] = {}  # the CPT database lists every section of a report on its own
    for r in parse_json(body, root, tool=TOOL).get("results") or []:
        cols = r.get("columns") or {}
        if cols.get(fields[0]):
            found.setdefault(cols[fields[0]], cols)
    if not found:
        die(f"No {library} documents matched {a.query!r}", EXIT_NOT_FOUND, tool=TOOL)
    if a.site == "cpt":
        info("cptdocumentdate is the database's own date, not the day of publication: that stands on the title page", tool=TOOL)
    for iid, cols in list(found.items())[: a.limit]:
        print(json.dumps({"itemid": iid, "title": " ".join((cols.get(fields[1]) or "").split()) or None, **{f: cols.get(f) for f in fields[2:]}, "fetch": f'fazan law hudoc text "{iid}" --site {a.site}'}, ensure_ascii=False), flush=True)


def _hudoc_site_meta(site: str, iid: str) -> dict[str, str]:
    """The record of a document in HUDOC-EXEC or HUDOC-ESC: its stored file, file type (PDF/DOCX/XML) and title."""
    root, library, _ = HUDOC_SITES[site]
    try:
        status, body, _, _ = cached_get(
            f"{root}/app/query/results",
            params={
                "query": f'contentsitename:{library} AND {HUDOC_STORE[site][0]}:"{iid.replace(chr(34), "")}"',
                "select": ",".join(HUDOC_STORE[site]),
                "sort": "",
                "start": 0,
                "length": 1,
            },
            headers={"Accept": "application/json"},
            timeout=60.0,
            ttl_s=FRESH_S,
            min_interval_s=0.5,
            tool=TOOL,
        )
        if status != 200:
            return {}
        results = json.loads(body.decode("utf-8")).get("results") or []
    except (SystemExit, ValueError):
        return {}
    return (results[0].get("columns") or {}) if results else {}


def _esc_identity(meta: dict[str, str], text: str) -> str:
    """confirmed if the document header names its complaint number (word-bounded) or both state and article/cycle of a conclusion."""
    flat = " ".join(text[:4000].split())
    compl = (meta.get("esccomplnum") or "").strip()
    if compl:
        return "confirmed" if re.search(rf"(?<!\d){re.escape(compl)}(?!\d)", flat) else "unconfirmed"
    parts = [p.strip() for p in (meta.get("esctitle") or "").split(" - ") if p.strip()]
    if len(parts) >= 3:
        state = parts[1]
        art_nums = re.findall(r"\d+", parts[2])
        has_state = bool(re.search(rf"\b{re.escape(state)}\b", flat, re.I))
        has_art = bool(art_nums) and all(re.search(rf"(?<!\d){n}(?!\d)", flat) for n in art_nums[:2])
        has_cycle = bool(re.search(rf"\b{re.escape(parts[0].split()[-1])}\b", flat, re.I)) if parts[0].split() else False
        return "confirmed" if has_state and (has_art or has_cycle) else "unconfirmed"
    return "unconfirmed"


def _exec_cpt_identity(iid: str, title: str, text: str) -> str:
    """Confirm HUDOC-EXEC/CPT against the actual downloaded text (never index metadata alone)."""
    flat = " ".join(text[:4000].split())
    if not flat:
        return "unconfirmed"
    if re.search(rf"(?<![\w/]){re.escape(iid)}(?![\w/])", flat, re.I):
        return "confirmed"
    for appno in re.findall(r"\b\d{3,6}/\d{2}\b", title):
        if re.search(rf"(?<!\d){re.escape(appno)}(?!\d)", flat):
            return "confirmed"
    # Case name before " v. " in EXEC titles
    m = re.search(r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ' -]{2,40})\s+v\.\s+([A-Za-zÀ-ÿ-]+)", title)
    if m and re.search(rf"\b{re.escape(m[1].strip().split()[0])}\b", flat, re.I) and re.search(rf"\b{re.escape(m[2])}\b", flat, re.I):
        return "confirmed"
    # CPT visit reports: p-esp-20200914-en is the visit to Spain that began on 14 September 2020 ("from 14 to 28 September 2020").
    visit = re.fullmatch(r"[a-z]+-([a-z]{3})-(\d{4})(\d{2})(\d{2})-[a-z]{2}", iid, re.I)
    if visit and re.search(r"\bCPT/Inf\b", flat):
        opening = flat[:1000]  # its title page; the body can name other countries and dates
        country = any(code == visit[1].upper() and re.search(rf"\b{name}\b", opening, re.I) for name, code in HUDOC_RESPONDENT_ALIASES.items())
        # Only the day the visit began counts: neither its end ("to 28 September 2020") nor the date of publication.
        for rest in re.findall(rf"\b(?:from|du|on|le|del|between|entre le) 0?{int(visit[4])}(?:er|st|nd|rd|th)?\b([^.]{{0,60}}?\b{visit[2]})\b", opening, re.I):
            month = next((MONTHS[w] for w in re.findall(r"[^\W\d_]+", rest.lower()) if w in MONTHS), 0)
            if country and month == int(visit[3]):
                return "confirmed"
    return "unconfirmed"


def _hudoc_site_text(a: argparse.Namespace) -> None:
    root, library, _ = HUDOC_SITES[a.site]
    iid = a.itemid.strip()
    citation_url = f"{root}/eng?i={quote(iid, safe='')}"
    content_id, content_type, title = iid, "docx", ""
    params: dict[str, str] = {"library": library, "id": iid}
    meta: dict[str, str] = {}
    if a.site in HUDOC_STORE:
        meta = _hudoc_site_meta(a.site, iid)
        _, store_id, store_type, title_field, *_ = HUDOC_STORE[a.site]
        title = " ".join((meta.get(title_field) or "").split())
        # HUDOC-ESC serves by the public id; there one stored XML file holds many conclusions.
        if a.site == "exec" and meta.get(store_id):
            content_id = meta["execcontentstoreid"]
            params = {"library": library, "id": content_id, "keyProperty": "execcontentstoreid", "propertyName": "EXECTitle"}
        raw_type = (meta.get(store_type) or "").strip().lower()
        content_type = "docx" if raw_type in ("", "msw8", "docx", "xml") else raw_type
        if content_type not in ("docx", "pdf", "html", "xml"):
            die(f"{root} reported unsupported document type {raw_type!r} for {iid}", EXIT_UPSTREAM, tool=TOOL)

    esc_dates: dict[str, str] = {}
    if a.site == "esc":
        if meta.get("escdatedec"):
            esc_dates["adopted_date"] = meta["escdatedec"][:10]
        if meta.get("escpublicationdate"):
            esc_dates["published_date"] = meta["escpublicationdate"][:10]
    esc_date_lines = "".join(
        f"- **{label}:** {esc_dates[key]}\n"
        for key, label in (("adopted_date", "Adopted"), ("published_date", "Published"))
        if key in esc_dates
    )

    if content_type == "pdf":
        pdf_name = safe_filename(f"hudoc_{a.site}_{iid}.pdf")
        status, body, headers, final_url = cached_get(
            f"{root}/app/conversion/pdf/",
            params={"library": library, "id": content_id, "filename": pdf_name},
            timeout=120.0,
            min_interval_s=0.5,
            tool=TOOL,
        )
        if status != 200 or not body.lstrip().startswith(b"%PDF"):
            die(f"{root} serves no PDF of {iid} to programs (HTTP {status}); open {citation_url} in a browser and store it with `fazan sources add`", EXIT_UPSTREAM if status >= 500 else EXIT_NOT_FOUND, tool=TOOL)
        extracted = pdf_text(body, marks=True)
        identity = _esc_identity(meta, extracted) if a.site == "esc" else _exec_cpt_identity(iid, title, extracted)
        _warn_identity(identity, iid)
        save_document(
            a.out, pdf_name.removesuffix(".pdf"), ".pdf", body, extracted,
            kind="document",
            title=title or f"{library} document `{iid}`",
            fields={"itemid": iid, "content_store_id": content_id, "version_or_as_of": iid, "identity": identity, **esc_dates},
            source_url=final_url, retrieved_at=headers[RETRIEVED_AT], citation_url=citation_url,
        )
        return

    status, body, headers, final_url = cached_get(
        f"{root}/app/conversion/{content_type}/html/body", params=params, timeout=90.0, min_interval_s=0.5, tool=TOOL
    )
    doc = _html_doc(body, headers) if status == 200 and body.strip() else None
    if doc is None:
        die(f"{root} serves no text of {iid} to programs (HTTP {status}); open {citation_url} in a browser and store it with `fazan sources add`", EXIT_UPSTREAM if status >= 500 else EXIT_NOT_FOUND, tool=TOOL)
    lines = [line for p in doc.xpath("//p|//h1|//h2|//h3|//h4|//h5|//h6|//li|//stitle") if (line := _block_text(p))]
    if not lines:
        die(f"{root} served an empty document body for {iid}: {final_url}", EXIT_UPSTREAM, tool=TOOL)
    identity = _esc_identity(meta, "\n".join(lines)) if a.site == "esc" else _exec_cpt_identity(iid, title, "\n".join(lines))
    _warn_identity(identity, iid)
    write_artifact(
        a.out,
        safe_filename(f"hudoc_{a.site}_{iid}.md"),
        f"# {title or f'{library} document `{iid}`'}\n\n{esc_date_lines}- **Citation URL:** {citation_url}\n\n---\n\n" + "\n\n".join(lines) + "\n",
        kind="document",
        source_url=final_url,
        retrieved_at=headers[RETRIEVED_AT],
        source_bytes=body,
        citation_url=citation_url,
        version_or_as_of=iid,
        extra={"itemid": iid, "identity": identity, **esc_dates},
    )


def _hudoc_results(terms: list[str], limit: int) -> list[dict[str, Any]]:
    params = {
        "query": " AND ".join(terms),
        "select": "itemid,docname,appno,ecli,kpdate,respondent,importance,languageisocode,doctype",
        "sort": "kpdate Descending",
        "start": 0,
        "length": limit,
    }
    status, body, _, _ = cached_get(
        HUDOC_SEARCH,
        params=params,
        headers={"Accept": "application/json"},
        timeout=60.0,
        ttl_s=1800,
        min_interval_s=0.5,
        tool=TOOL,
    )
    if status != 200:
        die(f"HUDOC search HTTP {status}: {body[:240].decode('utf-8', 'replace')}", EXIT_UPSTREAM, tool=TOOL)
    try:
        j = json.loads(body.decode("utf-8"))
    except ValueError as exc:
        die(f"HUDOC invalid JSON: {exc}", EXIT_UPSTREAM, tool=TOOL)
    return j.get("results") or []


def cmd_hudoc_search(a: argparse.Namespace) -> None:
    if getattr(a, "site", None):
        return _hudoc_site_search(a)
    if a.limit < 1:
        die("--limit has to be 1 or more", EXIT_USAGE, tool=TOOL)
    limits = ["contentsitename:ECHR"]
    if a.lang and a.lang.upper() != "ALL":
        lang = _hudoc_esc_term(a.lang.upper())
        if not re.fullmatch(r"[A-Z]{3}", lang):
            die(f"Invalid --lang {a.lang!r}: expected ENG, FRE, SPA or ALL", EXIT_USAGE, tool=TOOL)
        limits.append(f'languageisocode:"{lang}"')
    if a.respondent:
        resp = _hudoc_esc_term(a.respondent.upper())
        resp = HUDOC_RESPONDENT_ALIASES.get(resp, resp)
        if not re.fullmatch(r"[A-Z]{2,3}", resp):
            die(f"Invalid --respondent {a.respondent!r}: expected country name or ISO3 code such as ESP", EXIT_USAGE, tool=TOOL)
        limits.append(f'respondent:"{resp}"')
    words = " ".join(re.sub(r'"|\[GC\]', " ", a.query, flags=re.I).split())  # only HUDOC's summaries have [GC] in the name
    # HUDOC lists the newest first, so newer judgments that cite a case would hide the case itself.
    results = _hudoc_results([*limits, f'docname:"{_hudoc_esc_term(words)}"'], a.limit) if re.search(r"\w.* [vc]\. \w", words, re.I) else []
    # "M.S.S. v. Belgium and Greece transfer": the name ends with the last word in capitals after "v."
    if not results and (name := re.match(r"\S.*? [vc]\. (?:(?:the|and|of) )*[A-Z][\w-]*(?: (?:(?:the|and|of) )*[A-Z][\w-]*)*", words)) and name[0] != words:
        results = _hudoc_results([*limits, f'docname:"{_hudoc_esc_term(name[0])}"'], a.limit)
    known = {(r.get("columns") or {}).get("itemid") for r in results}
    if len(results) < a.limit:
        results += [r for r in _hudoc_results([*limits, *_hudoc_query_terms(a.query)], a.limit) if (r.get("columns") or {}).get("itemid") not in known]
    if not results:
        die(f"No HUDOC documents matched {a.query!r}", EXIT_NOT_FOUND, tool=TOOL)
    for item in results[: a.limit]:
        cols = item.get("columns") or {}
        iid = cols.get("itemid")
        print(
            json.dumps(
                {
                    "itemid": iid,
                    "docname": cols.get("docname"),
                    "appno": cols.get("appno"),
                    "ecli": cols.get("ecli"),
                    "kpdate": cols.get("kpdate"),
                    "respondent": cols.get("respondent"),
                    "importance": cols.get("importance"),
                    "lang": cols.get("languageisocode"),
                    "citation_url": f"https://hudoc.echr.coe.int/eng?i={iid}" if iid else None,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )


def _hudoc_metadata(iid: str) -> dict[str, str]:
    """HUDOC's record for an itemid, {} if there is none or the lookup failed."""
    try:
        _, body, _, _ = cached_get(
            HUDOC_SEARCH,
            params={"query": f'contentsitename:ECHR AND itemid:"{iid.replace(chr(34), "")}"', "select": "itemid,appno,doctype,kpdate", "sort": "", "start": 0, "length": 1},
            headers={"Accept": "application/json"},
            timeout=60.0,
            ttl_s=86400 * 7,
            min_interval_s=0.5,
            tool=TOOL,
        )
        results = json.loads(body.decode("utf-8")).get("results") or [{}]
    except (SystemExit, ValueError):
        return {}
    return results[0].get("columns") or {}


def _hudoc_identity(meta: dict[str, str], doc: Any) -> str:
    """Whether a page is the document asked for, by application number: confirmed | unconfirmed | wrong.

    HUDOC pages never show the itemid or the ECLI. Original judgments always show their application number; old
    Commission decisions, some translations, resolutions and advisory opinions do not, so those are never called wrong.
    """
    own = {n.strip() for n in (meta.get("appno") or "").split(";") if n.strip()}
    found = _numbers(doc, r"(?<![\d/])\d{1,5}/\d{2}(?!/?\d)")
    if found and found[0] in own:
        return "confirmed"
    text = doc.text_content()
    if own and meta.get("doctype") in ("HEJUD", "HFJUD") and not own & set(found) and not any(n in text for n in own):
        return "wrong"
    return "unconfirmed"


def _hudoc_itemid_of_ecli(ecli: str) -> str:
    """The original judgment for an ECLI: English or French before translations."""
    status, body, _, _ = cached_get(
        HUDOC_SEARCH,
        params={"query": f'contentsitename:ECHR AND ecli:"{ecli.replace(chr(34), "")}"', "select": "itemid,languageisocode", "sort": "", "start": 0, "length": 50},
        headers={"Accept": "application/json"},
        ttl_s=86400,
        min_interval_s=0.5,
        tool=TOOL,
    )
    if status != 200:
        die(f"HUDOC search HTTP {status} for {ecli}", EXIT_UPSTREAM, tool=TOOL)
    rows = [r.get("columns") or {} for r in parse_json(body, "HUDOC", tool=TOOL).get("results") or []]
    rows.sort(key=lambda r: (r.get("languageisocode") != "ENG", r.get("languageisocode") != "FRE", r.get("itemid") or ""))
    if not rows:
        die(f"HUDOC knows no document with {ecli}", EXIT_NOT_FOUND, tool=TOOL)
    return rows[0]["itemid"]


def cmd_hudoc_text(a: argparse.Namespace) -> None:
    if getattr(a, "site", None):
        return _hudoc_site_text(a)
    iid = a.itemid.strip()
    if iid.upper().startswith("ECLI:"):
        iid = _hudoc_itemid_of_ecli(iid.upper())
    meta = _hudoc_metadata(iid)

    def check(body: bytes, headers: dict[str, str]) -> str | None:
        doc = _html_doc(body, headers)
        if doc is None:
            return "a page without text (it may be a scan: open the document on the HUDOC site)"
        return f"a page that is not {iid} (application {meta.get('appno')})" if _hudoc_identity(meta, doc) == "wrong" else None

    status, body, headers, final_url = cached_get(
        HUDOC_BODY,
        params={"library": "ECHR", "id": iid},
        headers={"Accept": "text/html,application/xhtml+xml"},
        timeout=90.0,
        ttl_s=86400 * 7,
        min_interval_s=0.5,
        check=check,
        tool=TOOL,
    )
    if status not in (200, 204, 404):
        die(f"HUDOC HTTP {status} for {iid}", EXIT_UPSTREAM, tool=TOOL)
    if status != 200:
        die(f"HUDOC document not found or empty: {iid}", EXIT_NOT_FOUND, tool=TOOL)

    doc = _html_doc(body, headers)
    if doc is None:
        die(f"HUDOC returned a page without text for {iid}: {final_url}", EXIT_UPSTREAM, tool=TOOL)
    identity = _hudoc_identity(meta, doc)
    _warn_identity(identity, iid)
    lines = [line for p in doc.xpath("//p|//h1|//h2|//h3|//h4|//li") if (line := _block_text(p))]
    if not lines:
        lines = [" ".join(t.split()) for t in doc.xpath("//text()") if t.strip()]
    citation_url = f"https://hudoc.echr.coe.int/eng?i={iid}"
    md = f"# ECtHR HUDOC Document `{iid}`\n\n- **Citation URL:** {citation_url}\n- **Source:** {CREDITS['echr']}\n\n---\n\n" + "\n\n".join(lines) + "\n"
    write_artifact(
        a.out,
        safe_filename(f"hudoc_{iid}.md"),
        md,
        kind="document" if meta.get("doctype", "").endswith("COM") else "judgment",  # a communicated case: facts and questions, no ruling
        source_url=final_url,
        retrieved_at=headers[RETRIEVED_AT],
        source_bytes=body,
        citation_url=citation_url,
        version_or_as_of=iid,
        extra={"itemid": iid, "identity": identity},
    )
