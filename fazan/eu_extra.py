"""EU sources beside CELLAR: the European Parliament's open data (`fazan law eu ep`) and the Commission's register of
infringement decisions (`fazan law eu infringements`). Both are official, keyless, and read one question at a time.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from typing import Any
from urllib.parse import quote, urljoin

from fazan._law import FRESH_S, LANG_3_TO_2, _warn_identity, pdf_text, told_scans
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, cached_post_json, die, info, parse_json, safe_filename, write_artifact
from fazan.sources import _norm

TOOL = "law"
DAY_S = 86400
EU_LANGS = set(LANG_3_TO_2.values()) - {"CA"}


def _lang(value: str) -> str:
    """EN or ENG as EN."""
    lang = LANG_3_TO_2.get(value.upper(), value.upper())
    if lang not in EU_LANGS:
        die(f"--lang {value!r} is not an official EU language; use EN, ES, FR ...", EXIT_USAGE, tool=TOOL)
    return lang


def _limit(value: int, most: int) -> int:
    if not 1 <= value <= most:
        die(f"--limit must be 1 to {most}", EXIT_USAGE, tool=TOOL)
    return value


def _lines(pairs: list[tuple[str, Any]]) -> list[str]:
    """`- Label: value` without bold marks: `fazan evidence verify` compares quotations with these lines word for word."""
    return [f"- {label}: {' '.join(str(value).split())}" for label, value in pairs if value]


# ---------------- European Parliament ----------------

EP = "https://data.europarl.europa.eu"
EP_TYPES = ("adopted-texts", "procedures", "documents", "meps")
EP_MAX = 50  # also the most ids in one request: the server refuses an address with 100 of them
EP_WINDOW = 5000
EP_CAP = 10000  # the server never counts further
EP_WORKS = ("REPORT_PLENARY", "RESOLUTION_MOTION_JOINT", "RESOLUTION_MOTION")


def _ep(path: str, params: dict[str, Any] | None = None, *, ttl_s: int = FRESH_S, check: Any = None) -> tuple[dict[str, Any], bytes, dict[str, str], str]:
    """(answer, its bytes, headers, address); an unknown id or an empty search gives no rows."""
    url = f"{EP}/api/v2/{path}"
    # Without an explicit format the server may answer in RDF/XML.
    status, body, headers, final_url = cached_get(
        url, params={**(params or {}), "format": "application/ld+json"}, headers={"Accept": "application/ld+json"},
        timeout=120.0, ttl_s=ttl_s, min_interval_s=2.0, check=check, tool=TOOL,
    )
    if status in (204, 404):
        return {"data": []}, body, headers, final_url
    if status != 200:
        die(f"European Parliament HTTP {status} for {final_url}", EXIT_UPSTREAM, tool=TOOL)
    data = parse_json(body, "European Parliament", tool=TOOL)
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        die(f"the European Parliament changed its answer format: {final_url}", EXIT_UPSTREAM, tool=TOOL)
    return data, body, headers, final_url


def _tail(value: Any) -> str:
    """The code at the end of each address: def/ep-roles/RAPPORTEUR -> RAPPORTEUR."""
    return ", ".join(str(v).rsplit("/", 1)[-1] for v in (value if isinstance(value, list) else [value]) if v)


def _in_lang(values: Any, lang: str) -> str:
    values = values if isinstance(values, dict) else {}
    return " ".join((values.get(lang.lower()) or values.get("en") or next(iter(values.values()), "")).split())


def _ep_type(ep_id: str) -> str:
    if ep_id.isdigit():
        return "meps"
    if re.fullmatch(r"\d{4}-\d{4}[A-Z]?", ep_id):
        return "procedures"
    return "adopted-texts" if re.fullmatch(r"TA-\d+-\d{4}-\d{4}", ep_id) else "documents"


def _ep_id(text: str) -> str:
    """The API's id, also from the number printed on a document: P9_TA(2023)0236, A9-0188/2023, 2021/0106(COD)."""
    raw = re.sub(r"\s", "", text).upper()
    for pattern, form in (
        (r"P(\d+)_TA(?:-PROV)?\((\d{4})\)(\d{4})", r"TA-\1-\2-\3"),
        (r"T(\d+)-(\d{4})/(\d{4})", r"TA-\1-\3-\2"),
        (r"RC-B(\d+)-(\d{4})/(\d{4})", r"RC-\1-\3-\2"),
        (r"([ABC])(\d+)-(\d{4})/(\d{4})", r"\1-\2-\4-\3"),
        (r"(\d{4})[/-](\d{4}[A-Z]?)(?:\([A-Z]{3}\))?", r"\1-\2"),
    ):
        if m := re.fullmatch(pattern, raw):
            return m.expand(form)
    if not re.fullmatch(r"\d+|[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+", raw):
        die(f"{text!r} is not a European Parliament number (TA-9-2023-0236, A-9-2023-0188, 2021/0106(COD), or the number of an MEP)", EXIT_USAGE, tool=TOOL)
    return raw


def cmd_ep_search(a: argparse.Namespace) -> None:
    lang, limit, query = _lang(a.lang), _limit(a.limit, EP_MAX), " ".join(a.query.split())
    if not _norm(query):
        die("the query is empty", EXIT_USAGE, tool=TOOL)
    if a.year is not None and not 1950 <= a.year <= 2100:
        die(f"--year is not a year: {a.year}", EXIT_USAGE, tool=TOOL)
    find = {"adopted-texts": _ep_find_adopted, "procedures": _ep_find_procedures, "documents": _ep_find_documents, "meps": _ep_find_meps}[a.type]
    rows, note = find(query, a.year, lang, limit)
    if not rows:
        die(f"nothing found in {a.type} for {query!r}; {note}", EXIT_NOT_FOUND, tool=TOOL)
    for row in rows:
        print(json.dumps({"type": a.type, **row, "fetch": f"fazan law eu ep text {row['id']} --lang {lang}"}, ensure_ascii=False), flush=True)
    info(f"{len(rows)} shown; {note}", tool=TOOL)


def _ep_find_adopted(query: str, year: int | None, lang: str, limit: int) -> tuple[list[dict[str, Any]], str]:
    params = {"text": query, "search-language": lang.lower(), "language": lang.lower(), "limit": limit, **({"year": year} if year else {})}
    data = _ep("adopted-texts", params)[0]
    rows = [
        {"id": w["identifier"], "title": _in_lang(w.get("title_dcterms"), lang), "reference": w.get("notation_publicRegister") or w.get("label"), "date": w.get("document_date")}
        for w in data["data"]
    ]
    return rows, f"{(data.get('meta') or {}).get('total', 0)} matches in the server's full-text index for {lang}, best first; it wants all words close together, so also try single words"


def _ep_find_procedures(query: str, year: int | None, lang: str, limit: int) -> tuple[list[dict[str, Any]], str]:
    # `title` and `year` work here but are not in the API's own description, so check that they were applied.
    params = {"title": query, "search-language": lang.lower(), "limit": limit, **({"year": year} if year else {})}
    data = _ep("procedures", params)[0]
    total = (data.get("meta") or {}).get("total", 0)
    ids = [p["process_id"] for p in data["data"]]
    if total >= EP_CAP or (year and any(not i.startswith(f"{year}-") for i in ids)):
        die("the European Parliament did not apply the filter (or the words fit 10000 procedures or more): use rarer words", EXIT_UPSTREAM, tool=TOOL)
    full = {p["process_id"]: p for p in _ep(f"procedures/{','.join(ids)}")[0]["data"]} if ids else {}  # the list has no titles
    rows = [{"id": i, "title": _in_lang(full.get(i, {}).get("process_title"), lang), "reference": full.get(i, {}).get("label")} for i in ids]
    return rows, f"{total} matches in the server's index of {lang} titles (not of texts), best first"


def _ep_find_documents(query: str, year: int | None, lang: str, limit: int) -> tuple[list[dict[str, Any]], str]:
    if not year:
        die("--type documents needs --year: the server cannot search these titles, so they are read here, one year at a time", EXIT_USAGE, tool=TOOL)
    found = _ep("documents", {"year": year, "work-type": ",".join(EP_WORKS), "limit": EP_WINDOW}, ttl_s=DAY_S)[0]["data"]
    if any(f"-{year}-" not in w["identifier"] for w in found):
        die("the European Parliament did not apply the filter by year", EXIT_UPSTREAM, tool=TOOL)
    kinds = {w["identifier"]: _tail(w.get("work_type")) for w in found}
    ids = sorted(kinds, reverse=True)
    ids.sort(key=lambda i: EP_WORKS.index(kinds[i]) if kinds[i] in EP_WORKS else len(EP_WORKS))
    words, rows, read = _norm(query).split(), [], 0
    for start in range(0, len(ids), EP_MAX):
        batch = ids[start : start + EP_MAX]
        works = {_tail(w["id"]): w for w in _ep(f"documents/{','.join(batch)}", {"language": lang.lower()}, ttl_s=DAY_S)[0]["data"]}
        read += len(works)
        for i in batch:
            title = _in_lang(works.get(i, {}).get("title_dcterms"), lang)
            if title and all(w in _norm(title) for w in words):
                rows.append({"id": i, "title": title, "kind": kinds[i]})
        if len(rows) >= limit:
            break
    partial = "PARTIAL: " if read < len(ids) or len(found) >= EP_WINDOW else ""
    return rows[:limit], f"{partial}titles of {read} of {len(ids)} plenary reports and motions of {year} compared here, not by the server; other kinds of document are not covered"


def _ep_find_meps(query: str, year: int | None, lang: str, limit: int) -> tuple[list[dict[str, Any]], str]:
    if year:
        die("--year does not apply to --type meps", EXIT_USAGE, tool=TOOL)
    people = _ep("meps", {"limit": EP_CAP}, ttl_s=DAY_S)[0]["data"]
    words = _norm(query).split()
    rows = [{"id": p["identifier"], "title": p["label"]} for p in people if all(w in _norm(p["label"]) for w in words)]
    partial = "PARTIAL: " if len(people) >= EP_CAP else ""
    return rows[:limit], f"{partial}{len(rows)} matches among the names of {len(people)} present and former MEPs, compared here"


def _ep_procedure(r: dict[str, Any], lang: str) -> tuple[str, str | None, list[str]]:
    title = _in_lang(r.get("process_title"), lang)
    events = sorted(r.get("consists_of") or [], key=lambda e: (e.get("activity_date", ""), e["id"]))
    planned = sorted(r.get("was_scheduled_in") or [], key=lambda e: (e.get("activity_date", ""), e["id"]))
    people = sorted(r.get("had_participation") or [], key=lambda p: (_tail(p.get("participation_role")), p.get("activity_date", ""), p["id"]))

    def event(e: dict[str, Any]) -> str:
        papers = [d for k in ("based_on_a_realization_of", "decided_on_a_realization_of", "documented_by_a_realization_of") for d in e.get(k) or []]
        return f"- {e.get('activity_date', 'no date')}: {_tail(e.get('had_activity_type'))}" + (f" (documents: {_tail(sorted(papers))})" if papers else "") + f" [{_tail(e['id'])}]"

    body = _lines([("Title", title), ("Procedure", r.get("label")), ("Type", _tail(r.get("process_type"))), ("Current stage", _tail(r.get("current_stage")))])
    body += ["", "## Events", "", *map(event, events)] if events else []
    body += ["", "## On the plenary agenda", "", *map(event, planned)] if planned else []
    body += ["", "## Documents", "", *(f"- {_tail(d)}" for d in sorted(r["created_a_realization_of"]))] if r.get("created_a_realization_of") else []
    body += ["", "## People", ""] if people else []
    body += [
        f"- {_tail(p.get('participation_role'))}: MEP {_tail(p.get('had_participant_person')) or 'not given'}, {_tail(p.get('politicalGroup')) or 'no group given'}, {p.get('activity_date', 'no date')}"
        for p in people
    ]
    return title, max((e["activity_date"] for e in events if e.get("activity_date")), default=None), body


def _ep_mep(r: dict[str, Any]) -> tuple[str, str | None, list[str]]:
    def span(m: dict[str, Any]) -> tuple[str, str]:
        during = m.get("memberDuring") or {}
        return during.get("startDate", ""), during.get("endDate", "")

    body = _lines([("Name", r.get("label")), ("MEP number", r.get("identifier")), ("Citizenship", _tail(r.get("citizenship")))])
    body += ["", "## Mandates and functions", ""]
    for m in sorted(r.get("hasMembership") or [], key=lambda m: (*span(m), m["id"])):
        start, end = span(m)
        what = ", ".join(x for x in (_tail(m.get("role")), _tail(m.get("membershipClassification")), _tail(m.get("represents")), m.get("organization")) if x)
        body.append(f"- {start or 'no date'} to {end or 'today'}: {what}")
    return r.get("label") or "", None, body


def _ep_names(ep_id: str, r: dict[str, Any]) -> list[str]:
    """How the document itself prints its number, without spaces."""
    names = [r.get("notation_publicRegister"), r.get("label")]
    if m := re.fullmatch(r"(TA|RC|[ABC])-(\d+)-(\d{4})-(\d{4})", ep_id):
        kind, term, year, number = m.groups()
        names.append(f"P{term}_TA({year}){number}" if kind == "TA" else f"{'B' if kind == 'RC' else kind}{term}-{number}/{year}")
    return [re.sub(r"\s", "", n) for n in names if n]


def cmd_ep_text(a: argparse.Namespace) -> None:
    lang, ep_id = _lang(a.lang), _ep_id(a.id)
    kind = a.type or _ep_type(ep_id)

    def check(body: bytes, _: dict[str, str]) -> str | None:
        rows = parse_json(body, "European Parliament", tool=TOOL).get("data") or []
        return None if len(rows) == 1 and _tail(rows[0].get("id")) == ep_id else f"a record that is not {ep_id}"

    data, record, headers, record_url = _ep(f"{kind}/{quote(ep_id)}", check=check)
    if not data["data"]:
        die(f"the European Parliament has no {ep_id} in {kind}", EXIT_NOT_FOUND, tool=TOOL)
    r = data["data"][0]
    citation_url = f"{EP}/{r['id']}"
    stem = safe_filename(f"EP_{ep_id}_{lang}")
    source_url, retrieved_at, source = record_url, headers[RETRIEVED_AT], record
    extra: dict[str, Any] = {"id": ep_id, "ep_type": kind, "lang": lang}

    if kind in ("procedures", "meps"):
        title, as_of, body = _ep_procedure(r, lang) if kind == "procedures" else _ep_mep(r)
        extra["identity"] = "confirmed" if title else "unconfirmed"
        note = "Record of the European Parliament's open data, not a legal text. Codes in capitals are the Parliament's own."
    else:
        versions = {_tail(x["id"]).upper(): x for x in r.get("is_realized_by") or []}
        if lang not in versions:
            have = ", ".join(sorted(versions)) or "none"
            die(f"{ep_id} has no text in {lang}; languages with one: {have}", EXIT_NOT_FOUND, tool=TOOL)
        version = versions[lang]
        title, as_of = _in_lang(r.get("title_dcterms") or version.get("title"), lang), r.get("document_date")
        files = {_tail(f.get("format")): urljoin(EP + "/", f["is_exemplified_by"]) for f in version.get("is_embodied_by") or [] if f.get("is_exemplified_by")}
        corrected_by = sorted(_tail(c["id"] if isinstance(c, dict) else c) for c in r.get("inverse_corrects") or [])
        made = r.get("inverse_created_a_realization_of") or []
        body = _lines([
            ("Title", title),
            ("Full title", _in_lang(version.get("title_alternative"), lang)),
            ("Number", r.get("notation_publicRegister") or r.get("label")),
            ("Date", as_of),
            ("Kind", _tail(r.get("work_type"))),
            ("Procedure", _tail(sorted(x for x in made if isinstance(x, str) and "/proc/" in x))),
            ("Based on", _tail(sorted(x for x in r.get("adopts") or [] if isinstance(x, str)))),
            ("Corrected by", ", ".join(corrected_by)),
            ("Languages", ", ".join(sorted(versions))),
            *sorted((f"File {name}", url) for name, url in files.items()),
        ])
        if corrected_by:
            info(f"WARNING: {ep_id} has corrigenda; read them too: " + "; ".join(f"fazan law eu ep text {c}" for c in corrected_by), tool=TOOL)
        text = ""
        if files.get("PDF"):
            status, pdf, answer, pdf_url = cached_get(files["PDF"], headers={"Accept": "application/pdf"}, timeout=180.0, ttl_s=FRESH_S, min_interval_s=2.0, tool=TOOL)
            if status != 200 or not pdf.strip():
                die(f"European Parliament HTTP {status} or an empty answer for {files['PDF']}", EXIT_UPSTREAM, tool=TOOL)
            extra |= {"record_url": record_url, "record_sha256": hashlib.sha256(record).hexdigest(), "derived_from": f"{stem}.pdf"}
            source_url, retrieved_at, source = pdf_url, answer[RETRIEVED_AT], pdf
            text = pdf_text(pdf)
            extra |= told_scans(pdf, f"{stem}.pdf") if text else {}
        plain = re.sub(r"\s", "", text[:4000]).translate(dict.fromkeys(map(ord, "‐‑–"), "-"))
        extra |= {"title": title, "corrected_by": corrected_by, "identity": "confirmed" if any(n in plain for n in _ep_names(ep_id, r)) else "unconfirmed"}
        if files.get("PDF"):
            write_artifact(a.out, f"{stem}.pdf", source, kind="document", source_url=source_url, retrieved_at=retrieved_at, citation_url=citation_url, version_or_as_of=as_of, extra={k: v for k, v in extra.items() if k != "derived_from"})
        if not text:
            info(f"WARNING: no readable PDF text for {ep_id} in {lang}: only the record and the addresses of its files were saved", tool=TOOL)
        body += ["", "## Text of the PDF", "", text] if text else []
        note = "A document of the European Parliament. A text it adopted is not by itself the law in force: read the final act with `fazan law eu text <CELEX>`."
    _warn_identity(extra["identity"], ep_id)
    head = [f"# {title or ep_id}", "", f"- **Citation URL:** {citation_url}", "- **Source:** European Parliament Open Data Portal, CC BY 4.0", f"- **Note:** {note}"]
    write_artifact(
        a.out, f"{stem}.md", "\n".join([*head, "", "---", "", *body]) + "\n",
        kind="document",
        source_url=source_url, retrieved_at=retrieved_at, source_bytes=source, citation_url=citation_url, version_or_as_of=as_of, extra=extra,
    )


# ---------------- Commission infringement register ----------------

INFR = "https://ec.europa.eu/implementing-eu-law/search-infringement-decisions/"
INFR_WAIT_S = 45
INFR_MAX = 200
INFR_PAGE = 500
_ISO3 = dict(
    pair.split(":")
    for pair in (
        "AUT:AT BEL:BE BGR:BG CYP:CY CZE:CZ DEU:DE DNK:DK EST:EE GRC:EL GR:EL ESP:ES FIN:FI FRA:FR HRV:HR HUN:HU IRL:IE ITA:IT LTU:LT LUX:LU "
        "LVA:LV MLT:MT NLD:NL POL:PL PRT:PT ROU:RO SWE:SE SVN:SI SVK:SK GBR:UK GB:UK"
    ).split()
)


def _infr_wait(what: str) -> None:
    """When the register is out of order it takes the question and never answers. Asked again at once, it does the same."""
    info(f"asking the infringement register for {what}; it gets {INFR_WAIT_S} seconds to answer", tool=TOOL)


def _infr_post(path: str, query: dict[str, Any]) -> tuple[list[dict[str, Any]], int, bytes, dict[str, str], str]:
    """(rows, how many exist, answer, headers, address). The server ignores keys it does not know: `language` is one, `langCode` is right."""

    def check(body: bytes, _: dict[str, str]) -> str | None:
        data = parse_json(body, "the infringement register", tool=TOOL)
        ok = isinstance(data, dict) and isinstance(data.get("totalRows"), int) and isinstance(data.get("records") or [], list)
        return None if ok else "an unknown answer format"

    _infr_wait(path)
    status, body, headers, url = cached_post_json(
        INFR + "api/" + path, query, headers={"Accept": "application/json"}, timeout=float(INFR_WAIT_S), retries=0, ttl_s=FRESH_S, min_interval_s=1.0, check=check, tool=TOOL
    )
    if status != 200:
        die(f"the infringement register answered HTTP {status} for {path}", EXIT_UPSTREAM, tool=TOOL)
    data = parse_json(body, "the infringement register", tool=TOOL)
    return data.get("records") or [], data["totalRows"], body, headers, url


def _infr_reference() -> dict[str, list[dict[str, Any]]]:
    _infr_wait("its lists of countries and policies")
    status, body, _, url = cached_get(INFR + "api/referencedata/loadAll", headers={"Accept": "application/json"}, timeout=float(INFR_WAIT_S), retries=0, ttl_s=DAY_S, min_interval_s=1.0, tool=TOOL)
    data = parse_json(body, "the infringement register", tool=TOOL) if status == 200 else None
    if not isinstance(data, dict) or not all(data.get(k) for k in ("memberState", "dg", "policyArea", "flag")):
        die(f"the infringement register gave no reference data (HTTP {status}): {url}", EXIT_UPSTREAM, tool=TOOL)
    return data


def _infr_country(value: str, ref: dict[str, list[dict[str, Any]]]) -> str:
    code = _ISO3.get(value.strip().upper(), value.strip().upper())
    keys = {r["key"] for r in ref["memberState"]}
    found = {code} & keys or {r["key"] for r in ref["memberState"] if _norm(r["title"]) == _norm(value)}
    if len(found) != 1:
        die(f"--country {value!r} is not in the register; use ESP, ES or Spain. Codes: {', '.join(sorted(keys))}", EXIT_USAGE, tool=TOOL)
    return found.pop()


def _infr_policy(value: str, ref: dict[str, list[dict[str, Any]]]) -> dict[str, str]:
    """The filter for a policy area (the register's `dg`) or a topic (its `policyArea`).

    The server ignores a topic, and returns every case, unless the policy area it belongs to (ENER of ENER-98) is sent with it.
    """
    want = _norm(value)
    if not want:
        die("--policy is empty", EXIT_USAGE, tool=TOOL)
    for field in ("dg", "policyArea"):
        exact = {r["key"] for r in ref[field] if want in (_norm(r["key"]), _norm(r["title"]))}
        if exact:
            return _infr_filter(field, exact)
    loose = {(field, r["key"]): r["title"] for field in ("dg", "policyArea") for r in ref[field] if r["language"] == "EN" and want in _norm(r["title"])}
    if len(loose) != 1:
        some = loose or {("dg", r["key"]): r["title"] for r in ref["dg"] if r["language"] == "EN"}
        die(f"--policy {value!r} fits {len(loose)} policy areas and topics; use one code: " + "; ".join(f"{k} = {t}" for (_, k), t in list(some.items())[:40]), EXIT_USAGE, tool=TOOL)
    field, key = next(iter(loose))
    return _infr_filter(field, {key})


def _infr_filter(field: str, keys: set[str]) -> dict[str, str]:
    areas = {k.partition("-")[0] for k in keys} if field == "policyArea" else keys
    return {"dg": ",".join(sorted(areas)), **({"policyArea": ",".join(sorted(keys))} if field == "policyArea" else {})}


def _infr_ref(text: str) -> str | None:
    ref = re.sub(r"\s", "", text).upper()
    return ref if re.fullmatch(r"INFR\(\d{4}\)\d+", ref) else None


def _iso_day(text: str | None) -> str:
    """2/07/2020 (day/month/year) as 2020-07-02."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", (text or "").strip())
    return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}" if m else text or ""


def cmd_infr_search(a: argparse.Namespace) -> None:
    lang, limit = _lang(a.lang), _limit(a.limit, INFR_MAX)
    words = " ".join(a.query.split())
    ref_id = _infr_ref(a.ref or words)
    if a.ref and not ref_id:
        die(f"--ref {a.ref!r} is not a case number such as INFR(2020)2221", EXIT_USAGE, tool=TOOL)
    if words and not a.ref and ref_id:
        words = ""
    if not (words or ref_id or a.country or a.policy or a.active_only):
        die("give words, a case number, --country, --policy or --active-only", EXIT_USAGE, tool=TOOL)
    ref = _infr_reference()
    query: dict[str, Any] = {"langCode": lang, "page": 0, "size": limit, "sortColumns": "decisionDate" if a.decisions else "refId", "order": "desc"}
    query |= {"refId": ref_id} if ref_id else {}
    query |= {"title": words} if words else {}
    query |= {"memberState": _infr_country(a.country, ref)} if a.country else {}
    query |= _infr_policy(a.policy, ref) if a.policy else {}
    query |= {"activeCase": True} if a.active_only else {}
    rows, total, *_ = _infr_post("decisions" if a.decisions else "infringements", query)
    what = "decisions" if a.decisions else "cases"
    if not rows:
        die(f"the register has no {what} for this search; titles are in the language of the file (often English or French), so try single words in both", EXIT_NOT_FOUND, tool=TOOL)
    flags = {r["title"]: r["key"] for r in ref["flag"] if r["language"] == lang}
    for r in rows[:limit]:
        decisions = [r] if a.decisions else r.get("decisions") or []
        last = max((_iso_day(d.get("decisionDate")) for d in decisions), default="")
        latest = [d for d in decisions if _iso_day(d.get("decisionDate")) == last]
        print(json.dumps({
            "ref": r["infringementNumber"],
            "member_state": r.get("memberState"),
            "title": r.get("title"),
            "policy_area": r.get("leadDg"),
            "topics": [t for t in r.get("policyAreas") or [] if t] or None,
            "status": {"Yes": "active", "No": "closed"}.get(flags.get(r.get("activeInfringementCase"), ""), r.get("activeInfringementCase")),
            "decision" if a.decisions else "latest_decision": {"date": last, "type": "; ".join(d.get("decisionType") or "" for d in latest)} if latest else None,
            "court_references": sorted({d["normalCuriaReference"] for d in decisions if d.get("normalCuriaReference")}),
            "fetch": f'fazan law eu infringements text "{r["infringementNumber"]}" --lang {lang}',
        }, ensure_ascii=False), flush=True)
    info(f"{min(len(rows), limit)} of {total} {what} shown, newest first" + ("; the register gives no topic for many cases, so a topic filter misses them" if "policyArea" in query else ""), tool=TOOL)


def cmd_infr_text(a: argparse.Namespace) -> None:
    lang, ref_id = _lang(a.lang), _infr_ref(a.id)
    if not ref_id:
        die(f"{a.id!r} is not a case number such as INFR(2020)2221", EXIT_USAGE, tool=TOOL)
    query = {"refId": ref_id, "langCode": lang, "page": 0, "size": INFR_PAGE}
    cases, _, case_bytes, headers, case_url = _infr_post("infringements", query)
    if not cases:
        die(f"the register has no case {ref_id}; it holds only decisions the Commission has published", EXIT_NOT_FOUND, tool=TOOL)
    decisions, total, decision_bytes, _, decisions_url = _infr_post("decisions", query)
    if len(cases) != 1 or {r.get("infringementNumber") for r in (*cases, *decisions)} != {ref_id}:
        die(f"the register answered with other cases than {ref_id}", EXIT_UPSTREAM, tool=TOOL)
    case = cases[0]
    listed = case.get("decisions") or []
    if not len(decisions) == total == len(listed):
        die(f"{ref_id}: the case lists {len(listed)} decisions and the register returned {len(decisions)} of {total}; nothing was saved", EXIT_UPSTREAM, tool=TOOL)
    sig = lambda rows: sorted((_iso_day(d.get("decisionDate")), (d.get("decisionType") or "").strip()) for d in rows)  # noqa: E731
    if sig(listed) != sig(decisions):
        die(f"{ref_id}: the case's decision list disagrees with the returned decision records; nothing was saved", EXIT_UPSTREAM, tool=TOOL)
    decisions = sorted(decisions, key=lambda d: (_iso_day(d.get("decisionDate")), d.get("decisionType") or ""))
    identity = "confirmed" if case.get("title") and decisions else "unconfirmed"
    _warn_identity(identity, ref_id)
    court = sorted({d["normalCuriaReference"] for d in decisions if d.get("normalCuriaReference")})
    topics = list(dict.fromkeys(t for d in decisions for t in d.get("policyAreas") or [] if t))

    def line(d: dict[str, Any]) -> str:
        links = [
            f"{label} {d[key]}" + (f" <{d[key + 'URL']}>" if d.get(key + "URL") else "")
            for label, key in (("memo", "memo"), ("press release", "pressRelease"), ("Court of Justice case", "normalCuriaReference")) if d.get(key)
        ]
        return "- " + "; ".join([f"{_iso_day(d.get('decisionDate')) or 'no date'} (printed {d.get('decisionDate')}): {d.get('decisionType')}", *links])

    citation_url = f"{INFR}?version=v1&typeOfSearch=byCase&langCode={lang}&refId={quote(ref_id)}"
    head = [
        f"# {ref_id}: {case.get('memberState')}", "",
        f"- **Citation URL:** {citation_url}",
        "- **Source:** European Commission, register of infringement decisions",
        "- **Note:** These are steps of the Commission in an infringement procedure (Articles 258 to 260 TFEU), not judgments of the Court of Justice. "
        "They show what the Commission alleged, not that EU law was breached. A Court of Justice case number below leads to the Court's own decision.",
        "- **Decision numbers:** the register gives none; a decision is identified here by case number, date and type, with its memo or press release number.",
    ]
    body = ["## Case", "", *_lines([
        ("Infringement number", ref_id),
        ("Country", case.get("memberState")),
        ("Title", case.get("title")),
        ("Policy area", case.get("leadDg")),
        ("Topics", "; ".join(topics)),
        ("Type of infringement", case.get("caseType")),
        ("Active infringement case", case.get("activeInfringementCase")),
        ("Non-communication case", case.get("nonCommunicationCase")),
    ]), "", f"## Decisions of the Commission in {ref_id}", "", *map(line, decisions)]
    write_artifact(
        a.out, safe_filename(f"{ref_id}_{lang}") + ".md", "\n".join([*head, "", "---", "", *body]) + "\n",
        kind="document",
        source_url=case_url, retrieved_at=headers[RETRIEVED_AT], source_bytes=case_bytes, citation_url=citation_url,
        version_or_as_of=_iso_day(decisions[-1].get("decisionDate")) if decisions else None,
        extra={
            "id": ref_id, "lang": lang, "member_state": case.get("memberState"), "title": case.get("title"),
            "decisions": len(decisions), "court_references": court, "decisions_url": decisions_url, "decisions_sha256": hashlib.sha256(decision_bytes).hexdigest(), "identity": identity,
        },
    )


# ---------------- parser ----------------


def add_eu_parsers(eu: Any) -> None:
    ep = eu.add_parser("ep", help="European Parliament open data: adopted texts, procedures, reports and motions, MEPs").add_subparsers(dest="ep_cmd", required=True)
    p = ep.add_parser("search", help="Adopted texts by content, procedures by title (both on the server); reports and motions of one year, and MEPs by name (compared here)")
    p.add_argument("query")
    p.add_argument("--type", default="adopted-texts", choices=EP_TYPES)
    p.add_argument("--year", type=int, help="YYYY; needed for documents")
    p.add_argument("--lang", default="EN", help="Language of the words and titles: EN, ES, FR ...")
    p.add_argument("--limit", type=int, default=10, help=f"At most {EP_MAX} (default 10)")
    p.set_defaults(fn=cmd_ep_search)
    p = ep.add_parser("text", help="Save one record as Markdown; for documents also the PDF and its text")
    p.add_argument("id", help='TA-9-2023-0236, "P9_TA(2023)0236", A9-0188/2023, "2021/0106(COD)", or the number of an MEP')
    p.add_argument("--type", choices=EP_TYPES, help="Only if the number alone does not show it")
    p.add_argument("--lang", default="EN")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_ep_text)

    infr = eu.add_parser("infringements", help="Commission register of infringement decisions against member states (not Court judgments)").add_subparsers(dest="infr_cmd", required=True)
    p = infr.add_parser("search", help="Search cases, or single decisions, newest first")
    p.add_argument("query", nargs="?", default="", help='Words of the title (all must occur), or "INFR(2020)2221"')
    p.add_argument("--ref", help="Case number, e.g. INFR(2020)2221")
    p.add_argument("--country", help="ESP, ES or Spain")
    p.add_argument("--policy", help="Policy area or topic, by code or name: ENV, ENV-1, Air")
    p.add_argument("--active-only", action="store_true", help="Only cases still open")
    p.add_argument("--decisions", action="store_true", help="One line per decision instead of per case")
    p.add_argument("--lang", default="EN", help="Language of the labels; titles are not translated")
    p.add_argument("--limit", type=int, default=20, help=f"At most {INFR_MAX} (default 20)")
    p.set_defaults(fn=cmd_infr_search)
    p = infr.add_parser("text", help="Save one case with all its published decisions")
    p.add_argument("id", help='"INFR(2020)2221"')
    p.add_argument("--lang", default="EN")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_infr_text)
