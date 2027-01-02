"""EU acts and Court of Justice rulings from CELLAR, the store behind EUR-Lex."""
from __future__ import annotations

import argparse
import io
import json
import re
from typing import Any
from urllib.parse import quote, urljoin

from lxml import etree, html as lxml_html

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, in_run, info, run_memo, safe_filename, write_artifact
from fazan._law import FRESH_S, LANG_3_TO_2, TOOL, _TRANSITION, _check_date8, _html_doc, _iso_date, _numbers, _warn_identity
from fazan.passages import FOOTNOTES
from fazan.stored import court_kind

CELLAR_SPARQL = "https://publications.europa.eu/webapi/rdf/sparql"
CELLAR_CELEX = "https://publications.europa.eu/resource/celex/"
# CELLAR serves only the exact format it stores. Recent CJEU texts often exist as text/html alone, and a PDF
# is found only under its subtype. One request can name them all.
CELLAR_FORMATS = (
    "application/xhtml+xml",
    "text/html",
    ", ".join(("application/pdf;type=pdfa2a", "application/pdf;type=pdfa1a", "application/pdf;type=pdfa1b", "application/pdf;type=pdfx", "application/pdf")),
)


def _eurlex_url(celex: str, lang3: str) -> str:
    lang2 = LANG_3_TO_2.get(lang3.upper(), "EN")
    return f"https://eur-lex.europa.eu/legal-content/{lang2}/TXT/?uri=CELEX:{celex}"


def _cellar_sparql(query: str, ttl_s: int = FRESH_S) -> tuple[list[str], list[dict[str, str]]]:
    status, body, _, _ = cached_get(
        CELLAR_SPARQL,
        params={"query": query, "format": "application/sparql-results+json"},
        headers={"Accept": "application/sparql-results+json"},
        timeout=90.0,
        ttl_s=ttl_s,
        min_interval_s=0.3,
        tool=TOOL,
    )
    if status != 200:
        die(f"CELLAR SPARQL HTTP {status}: {body[:300].decode('utf-8', 'replace')}", EXIT_UPSTREAM, tool=TOOL)
    try:
        j = json.loads(body.decode("utf-8"))
    except ValueError as exc:
        die(f"CELLAR SPARQL invalid JSON: {exc}", EXIT_UPSTREAM, tool=TOOL)
    try:  # an answer in another form must not look like "nothing found"
        cols = j["head"]["vars"]
        rows = [{c: b.get(c, {}).get("value", "") for c in cols} for b in j["results"]["bindings"]]
    except (KeyError, TypeError, AttributeError):
        die("CELLAR SPARQL answered in an unexpected form", EXIT_UPSTREAM, tool=TOOL)
    return cols, rows


def _eu_search_author(author: str, tokens: list[str], lang3: str, limit: int) -> None:
    """Newest documents of one EU body, of any kind. Most agency papers have no CELEX: they are cited by CELLAR address."""
    if not re.fullmatch(r"[A-Z0-9_-]+", author):
        die(f"--author must be an EU body code such as EDPS, got {author!r}", EXIT_USAGE, tool=TOOL)
    title_filter = f"?title bif:contains '{' AND '.join(f'"{t}"' for t in tokens)}' ." if tokens else ""
    q = f"""PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?work ?date ?title ?celex WHERE {{
  ?work cdm:work_created_by_agent <http://publications.europa.eu/resource/authority/corporate-body/{author}> ;
        cdm:work_date_document ?date .
  ?expr cdm:expression_belongs_to_work ?work ;
        cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/{lang3}> ;
        cdm:expression_title ?title .
  {title_filter}
  OPTIONAL {{ ?work cdm:resource_legal_id_celex ?celex }}
}} ORDER BY DESC(?date) LIMIT {limit * 3}"""
    _, rows = _cellar_sparql(q, ttl_s=FRESH_S)
    if not rows:
        die(f"No {lang3} documents by {author} in CELLAR" + (f" with {' '.join(tokens)!r} in the title" if tokens else ""), EXIT_NOT_FOUND, tool=TOOL)
    for r in list({r["work"]: r for r in reversed(rows)}.values())[::-1][:limit]:
        celex = r.get("celex") or None
        fetch = f'fazan law eu text "{celex}" --lang {lang3}' if celex else f"fazan sources get {r['work']} --lang {lang3}"
        emit({"celex": celex, "work": r["work"], "date": r["date"], "title": r["title"], "fetch": fetch})


# A title whose first verb changes another act. "on consumer rights, amending Directive 93/13/EEC" has a subject of its own.
_CHANGES_ANOTHER = re.compile(r"(?:(?!\b(?:on|concerning|laying down|establishing|relating|regarding|sobre|relativ[oa]|por el que se establecen?)\b).)*?\b(?:amend|modif|adjust|adapt|correct|repeal|implement|supplement|derogat|extend|fixing|por (?:el|la) que se (?:modifica|deroga|corrige|adapta|completa|fija))", re.I | re.S)


def cmd_eu_search(a: argparse.Namespace) -> None:
    lang3 = a.lang.upper()
    if not re.fullmatch(r"[A-Z]{3}", lang3):
        die(f"Invalid --lang {a.lang!r}: expected 3-letter EU language code such as ENG, SPA, FRA", EXIT_USAGE, tool=TOOL)
    tokens = [t for t in re.findall(r"[\w-]+", a.query) if len(t) >= 2]
    if a.author:
        return _eu_search_author(a.author.upper(), tokens, lang3, a.limit)
    if not tokens:
        die(f"EU search query needs at least one word (>=2 chars), got {a.query!r}", EXIT_USAGE, tool=TOOL)
    bif_expr = " AND ".join(f'"{t}"' for t in tokens)
    sector_filter = ""
    if acts := getattr(a, "acts", False):
        sector_filter = 'FILTER(REGEX(STR(?celex), "^3[0-9]{4}[A-Z]+[0-9]+(\\\\([0-9]+\\\\))?$")) OPTIONAL { ?work cdm:resource_legal_in-force ?force }'
    elif a.sector == "3":
        sector_filter = 'FILTER(STRSTARTS(STR(?celex), "3"))'
    elif a.sector == "6":
        sector_filter = 'FILTER(STRSTARTS(STR(?celex), "6"))'

    # Use Virtuoso full-text index (bif:contains) and sort client-side for <1s responses.
    fetch_lim = 200 if acts else min(200, max(a.limit * 5, 40))
    q = f"""PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT ?celex ?date ?title ?ecli{" ?force" if acts else ""} WHERE {{
  ?expr cdm:expression_title ?title ;
        cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/{lang3}> ;
        cdm:expression_belongs_to_work ?work .
  ?title bif:contains '{bif_expr}' .
  ?work cdm:resource_legal_id_celex ?celex .
  {sector_filter}
  OPTIONAL {{ ?work cdm:work_date_document ?date }}
  OPTIONAL {{ ?work cdm:case-law_ecli ?ecli }}
}} {"ORDER BY STRLEN(STR(?title)) " if acts else ""}LIMIT {fetch_lim}"""
    _, rows = _cellar_sparql(q, ttl_s=FRESH_S)
    if not rows:
        die(f"No EU CELLAR works matched {a.query!r} (lang={lang3}, sector={a.sector}): every word has to be in the title, so try fewer. This does not show that no such act exists", EXIT_NOT_FOUND, tool=TOOL)

    # Deduplicate by celex and sort descending by date client-side
    seen: dict[str, dict[str, str]] = {}
    for r in rows:
        c = r.get("celex", "")
        if c and (c not in seen or (r.get("date", "") > seen[c].get("date", ""))):
            seen[c] = r
    ordered = sorted(seen.values(), key=lambda r: r.get("date", ""), reverse=True)
    if acts:
        ordered.sort(key=lambda r: (bool(_CHANGES_ANOTHER.match(r["title"])), r.get("force") == "0", {"R": 0, "L": 0, "D": 1}.get(r["celex"][5], 2), len(r["title"])))
    ordered = ordered[: a.limit]
    for r in ordered:
        celex = r["celex"]
        out_obj: dict[str, Any] = {
            "celex": celex,
            "date": r.get("date") or None,
            "title": r.get("title"),
            "citation_url": _eurlex_url(celex, lang3),
        }
        if r.get("ecli"):
            out_obj["ecli"] = r["ecli"]
        if r.get("force"):
            out_obj["in_force"] = r["force"] != "0"
        emit(out_obj)


def _eu_consolidated_versions(celex: str) -> list[dict[str, str]]:
    return run_memo(("consolidated versions", celex), lambda: _eu_ask_versions(celex))


def _eu_ask_versions(celex: str) -> list[dict[str, str]]:
    safe_c = re.sub(r"[^A-Za-z0-9()/_-]", "", celex)
    q = f"""PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?cons_celex ?date WHERE {{
  ?base cdm:resource_legal_id_celex "{safe_c}"^^<http://www.w3.org/2001/XMLSchema#string> .
  ?cons cdm:act_consolidated_based_on_resource_legal ?base ;
        cdm:resource_legal_id_celex ?cons_celex .
  OPTIONAL {{ ?cons cdm:work_date_document ?date }}
}} ORDER BY DESC(?date) LIMIT 2000"""
    _, rows = _cellar_sparql(q, ttl_s=FRESH_S)
    if not rows:
        # Retry with untyped literal in case CELLAR literal typing varies
        q2 = f"""PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?cons_celex ?date WHERE {{
  ?base cdm:resource_legal_id_celex ?bc .
  FILTER(STR(?bc) = "{safe_c}")
  ?cons cdm:act_consolidated_based_on_resource_legal ?base ;
        cdm:resource_legal_id_celex ?cons_celex .
  OPTIONAL {{ ?cons cdm:work_date_document ?date }}
}} ORDER BY DESC(?date) LIMIT 2000"""
        _, rows = _cellar_sparql(q2, ttl_s=FRESH_S)
    return _newest_first(rows)


def _newest_first(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    for r in rows:  # CELLAR can leave out the date of a version, which its number holds too
        if not r.get("date") and (dated := re.search(r"-(\d{4})(\d\d)(\d\d)$", r.get("cons_celex", ""))):
            r["date"] = "-".join(dated.groups())
    rows.sort(key=lambda r: (r.get("date") or "", r.get("cons_celex") or ""), reverse=True)
    return rows


def _eu_versions_until(rows: list[dict[str, str]], iso_cutoff: str) -> list[dict[str, str]]:
    return [r for r in rows if r.get("date") and r["date"] <= iso_cutoff]


_SPARQL_PREFIXES = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
"""


_MOST_ROWS = 10000


def _celex_literal(celex: str) -> str:
    return f'"{re.sub(r"[^A-Za-z0-9()/_-]", "", celex)}"^^xsd:string'


def _eu_act_status(celex: str, iso_cutoff: str) -> tuple[str, str, str]:
    """CELLAR's dates for a base act: (status, text, date of the document). CELLAR labels are leads, not proof."""
    q = _SPARQL_PREFIXES + f"""SELECT DISTINCT ?doc ?entry ?end WHERE {{
  ?w cdm:resource_legal_id_celex {_celex_literal(celex)} .
  OPTIONAL {{ ?w cdm:work_date_document ?doc }}
  OPTIONAL {{ ?w cdm:resource_legal_date_entry-into-force ?entry }}
  OPTIONAL {{ ?w cdm:resource_legal_date_end-of-validity ?end }}
}} LIMIT 200"""
    rows = run_memo(("dates", celex), lambda: _cellar_sparql(q, ttl_s=FRESH_S)[1])
    # CELLAR writes 1001-01-01 for a date it does not know.
    dates = {k: sorted({r[k] for r in rows if r.get(k, "") > "1900"}) for k in ("doc", "entry", "end")}
    doc = dates["doc"][0] if dates["doc"] else ""
    if celex.startswith(("5", "6")) or "R(" in celex:
        return "not_applicable", "", doc
    if not dates["entry"] or not dates["end"]:
        return "unknown", "CHECK: CELLAR gives no dates of validity", doc
    if iso_cutoff > dates["end"][-1]:  # the last day of validity
        return "not_in_force", f"ACT NOT IN FORCE after {dates['end'][-1]} (CELLAR); {_TRANSITION}", doc
    if iso_cutoff > dates["end"][0]:
        return "unknown", (
            f"CHECK: CELLAR gives several end dates ({', '.join(dates['end'])}); "
            "the act may have ended for some Member States or provisions only"
        ), doc
    if iso_cutoff < dates["entry"][0]:
        return "not_yet_in_force", f"ACT NOT YET IN FORCE, starts {dates['entry'][0]} (CELLAR)", doc
    later = [d for d in dates["entry"] if d > iso_cutoff]
    note = f"; parts start later: {', '.join(later)}" if later else ""
    return "in_force", f"in force on {iso_cutoff} (CELLAR){note}; check the act for its dates of application", doc


def _eu_amending(celex: str, until: str) -> list[str] | None:
    """The acts that amended this one with effect by a date; None if the lookup failed. Corrigenda do not count."""
    q = _SPARQL_PREFIXES + f"""SELECT DISTINCT ?c ?d ?entry WHERE {{ ?w cdm:resource_legal_id_celex {_celex_literal(celex)} .
  ?o cdm:resource_legal_amends_resource_legal ?w ; cdm:resource_legal_id_celex ?c .
  OPTIONAL {{ ?o cdm:work_date_document ?d }} OPTIONAL {{ ?o cdm:resource_legal_date_entry-into-force ?entry }} }} LIMIT 500"""
    try:
        rows = run_memo(("amended by, with its days", celex), lambda: _cellar_sparql(q, ttl_s=FRESH_S)[1])
    except SystemExit:
        return None
    return sorted({r["c"] for r in rows if "R(" not in r.get("c", "R(") and (r.get("entry") or r.get("d") or "")[:10] <= until})


def _eu_amended(celex: str, until: str = "") -> bool | None:
    """Whether any act in CELLAR amends this one, or did by a date; None if the lookup failed. Corrigenda do not count."""
    q = _SPARQL_PREFIXES + f"""SELECT DISTINCT ?c ?d WHERE {{ ?w cdm:resource_legal_id_celex {_celex_literal(celex)} .
  ?o cdm:resource_legal_amends_resource_legal ?w ; cdm:resource_legal_id_celex ?c .
  OPTIONAL {{ ?o cdm:work_date_document ?d }} }} LIMIT 500"""
    try:
        rows = run_memo(("amended by", celex), lambda: _cellar_sparql(q, ttl_s=FRESH_S)[1])
    except SystemExit:
        return None
    return any("R(" not in r.get("c", "") and (not until or not r.get("d") or r["d"][:10] <= until) for r in rows)


def _eu_ask_for_all(celexes: list[str]) -> None:
    """Ask CELLAR in two questions for the consolidated versions of all these acts and for the acts that amended them, and keep the answers for this run.

    One by one they were 3 of the 5 requests for each act, and the site gets one request every 0.3 seconds from all runs on a computer together."""
    if not in_run():
        return
    for i in range(0, len(celexes), 100):  # CELLAR cuts off queries of about 8,000 characters
        some = celexes[i : i + 100]
        acts = f"VALUES ?act {{ {' '.join(map(_celex_literal, some))} }} ?w cdm:resource_legal_id_celex ?act ."
        for key, kept, q in (
            ("consolidated versions", _newest_first, f"""SELECT DISTINCT ?act ?cons_celex ?date WHERE {{ {acts}
  ?cons cdm:act_consolidated_based_on_resource_legal ?w ; cdm:resource_legal_id_celex ?cons_celex .
  OPTIONAL {{ ?cons cdm:work_date_document ?date }} }} LIMIT {_MOST_ROWS}"""),
            ("amended by", list, f"""SELECT DISTINCT ?act ?c ?d WHERE {{ {acts}
  ?o cdm:resource_legal_amends_resource_legal ?w ; cdm:resource_legal_id_celex ?c .
  OPTIONAL {{ ?o cdm:work_date_document ?d }} }} LIMIT {_MOST_ROWS}"""),
        ):
            rows = _cellar_sparql(_SPARQL_PREFIXES + q, ttl_s=FRESH_S)[1]
            if len(rows) >= _MOST_ROWS:  # perhaps not all: each act is then asked for by itself
                continue
            for celex in some:
                run_memo((key, celex), lambda own=[{k: v for k, v in r.items() if k != "act"} for r in rows if r["act"] == celex], kept=kept: kept(own))


def _eu_base_celex(consolidated: str) -> str:
    """The act a consolidated CELEX is based on. Its sector is not in the number: 02000A1215(01)-... belongs to 22000A1215(01)."""
    rest = consolidated[1:].rsplit("-", 1)[0]
    # The first pattern needs this version to exist; the second finds the act from any of its versions.
    for pattern in (
        f"?cons cdm:resource_legal_id_celex {_celex_literal(consolidated)} ; cdm:act_consolidated_based_on_resource_legal ?base . "
        "?base cdm:resource_legal_id_celex ?c",
        f"VALUES ?c {{ {' '.join(_celex_literal(sector + rest) for sector in '32145')} }} "
        "?base cdm:resource_legal_id_celex ?c . ?cons cdm:act_consolidated_based_on_resource_legal ?base",
    ):
        q = _SPARQL_PREFIXES + f"SELECT DISTINCT ?c WHERE {{ {pattern} }} LIMIT 50"
        found = sorted((r["c"] for r in _cellar_sparql(q, ttl_s=FRESH_S)[1] if r.get("c")), key=lambda c: (c[1:] != rest, c[0] != "3", c))
        if found:
            return found[0]
    return f"3{rest}"


# After a repeal CELLAR adds a "version" that is only a notice with the title of the act and of the one that repealed it.
_REPEAL_NOTICE = re.compile(r"^(?:repealed by|derogad[oa] por|abrogée? par)\s*:?$", re.I | re.M)


def _eu_wordings(celex: str, lang: str) -> list[dict[str, str]]:
    """The consolidated versions of an act that hold its text, newest first: without the notice of its repeal."""
    versions = _eu_consolidated_versions(celex)
    if versions:
        newest = max(versions, key=lambda v: v.get("date") or "")
        text = _eu_text(newest["cons_celex"], celex, (newest.get("date") or "")[:10], lang) or ""
        if len(text) < 5000 and _REPEAL_NOTICE.search(text) and not re.search(r"^(?:Article|Artículo) (?:1|premier)\b", text, re.M):
            return [v for v in versions if v is not newest]
    return versions


def _eu_languages(celexes: list[str]) -> dict[str, tuple[str, list[str]]] | None:
    """{CELEX: (document date, languages with a readable text)} for those CELLAR knows; None if the lookup failed."""
    rows: list[dict[str, str]] = []
    for i in range(0, len(celexes), 100):  # CELLAR cuts off queries of about 8,000 characters
        q = _SPARQL_PREFIXES + f"""SELECT DISTINCT ?c ?d ?l WHERE {{
  VALUES ?c {{ {' '.join(_celex_literal(c) for c in celexes[i : i + 100])} }}
  ?w cdm:resource_legal_id_celex ?c .
  OPTIONAL {{ ?w cdm:work_date_document ?d }}
  OPTIONAL {{
    ?e cdm:expression_belongs_to_work ?w ; cdm:expression_uses_language ?l .
    ?m cdm:manifestation_manifests_expression ?e ; cdm:manifestation_type ?t .
    FILTER(STR(?t) NOT IN ("print", "fmx4", "xml"))
  }}
}} LIMIT 10000"""
        try:
            rows += _cellar_sparql(q, ttl_s=FRESH_S)[1]
        except SystemExit:
            return None
    found: dict[str, tuple[str, set[str]]] = {}
    for r in rows:
        langs = found.setdefault(r["c"], (r.get("d", ""), set()))[1]
        if r.get("l"):
            langs.add(r["l"].rsplit("/", 1)[-1])
    return {c: (d, sorted(langs)) for c, (d, langs) in sorted(found.items())}


def _eu_dated(text: str, iso: str) -> bool:
    """Whether text holds this date the way the Official Journal prints it: 5.5.2015, or 2015.5.5. in Hungarian."""
    y, m, d = (int(x) for x in iso[:10].split("-"))
    return bool(re.search(rf"(?<!\d)(0?{d}\.0?{m}\.{y}|{y}\.0?{m}\.0?{d})(?!\d)", text))


def _eu_corrigenda(base_celex: str, consolidated_on: str, text: str) -> list[dict[str, Any]] | None:
    """Corrigenda of an act; for a consolidated text only those published later. None if the lookup failed.

    A consolidated text can include a corrigendum newer than its own date. It then names it with its OJ date.
    """
    found = run_memo(("corrigenda", base_celex), lambda: _eu_languages([f"{base_celex}R({n:02d})" for n in range(1, 100)]))
    if found is None:
        return None
    return [
        {"celex": c, "date": d or None, "langs": langs, "listed_in_text": bool(consolidated_on and d and _eu_dated(text[:20000], d))}
        for c, (d, langs) in found.items()
        if not (consolidated_on and d) or d > consolidated_on
    ]


# Older court pages name themselves with one letter: 61974J0041 for 61974CJ0041.
_OLD_COURT_LETTERS = {"CJ": "J", "CC": "C", "CO": "O", "CV": "V", "TJ": "A", "TO": "B"}


def _eu_identity(celex: str, base_celex: str, dated: str, doc: Any) -> str:
    """Whether a page is the document asked for: confirmed | unconfirmed | wrong.

    A CELEX number in the page title decides. Otherwise the act or case number must be the first one in the text, or
    stand as a label near the top: (2007/488/EC), C/2025/1688, COM(2020) 610. It is always present, somewhere, in
    regulations, directives, decisions and court documents, so only those are ever called wrong for lacking it.
    dated is the date a corrigendum or a consolidated text must show, to tell it from the others of the same act.
    """
    title = " ".join((doc.findtext(".//title") or "").split())
    text = " ".join(" ".join(doc.itertext()).split())
    right_date = not dated or _eu_dated(text[:1000], dated)
    own = {re.sub(r"-\d{8}$", "", c)[1:] for c in (celex, base_celex)}
    if celex.startswith("6") and celex[5:7] in _OLD_COURT_LETTERS:
        own.add(celex[1:5] + _OLD_COURT_LETTERS[celex[5:7]] + celex[7:])
    announced = re.findall(r"(?<![\dA-Z_])[\dE]?(\d{4}[A-Z]{1,2}\d{3,5}(?:\(\d+\))?(?:R\(\d+\)|_(?!(?:EN|ES|FR)\b)[A-Z]+)?)", title)
    shown = {day for number, day in re.findall(r"(?<!\d)0(\d{4}[A-Z]{1,2}\d{3,5}(?:\(\d+\))?)-(\d{8})(?!\d)", title) if number in own}
    if dated and re.fullmatch(r"0.*-\d{8}", celex) and shown and celex[-8:] not in shown:
        return "wrong"  # another version of the same act
    if own & set(announced):
        return "confirmed" if right_date or "R(" in celex else "unconfirmed"
    if announced:  # a summary (_RES) or the act itself instead of its corrigendum is close, but not the same
        close = any(o.startswith(c) or c.startswith(o) for o in own for c in announced)
        return "unconfirmed" if close else "wrong"
    number = re.match(r"[\dE](\d{4})[A-Z]+(\d+)(\(\d+\))?", base_celex)
    if not number or (number[3] and not celex.startswith("6")):  # 32012D1218(01) is a date, not an act number
        return "unconfirmed"

    year, n = number[1], int(number[2])
    forms = {f"{year}/{n}", f"{n}/{year}", f"{n}/{year[2:]}", f"{n}-{year[2:]}"} | ({f"{year[2:]}/{n}"} if year < "2000" else set())
    # Skips Official Journal pages (L 304/64) and dates (23/11/1995).
    found = _numbers(doc, r"(?<![\d/.])(?<!\b[LC] )\d{1,5}[/-]\d{1,5}(?!/?\d)")
    labelled = f"({year}/{n}/" in text[:2000] or re.search(
        rf"\bC/{year}/{n}(?!\d)" + (rf"|\({year}\) ?{n}(?!\d)" if celex.startswith("5") else ""), text[:500]
    )
    # The summary above a judgment names the acts it is about, and sometimes other cases, before its own: "In Case C-123/30". A provisional
    # text has no CELEX number. Further down an appeal names the judgment under appeal, and any text the cases it cites.
    case = None
    if celex.startswith("6") and celex[5] in "CTF":
        one = r"(?<!\w)([CTF])\s?[-\u2010-\u2013]\s?(\d{1,5})/(\d\d)(?!\d)"
        of = r"\b(?:In (?:Joined )?Cases?|En (?:el asunto|los asuntos)(?: acumulados)?|Dans (?:l['’] ?affaire|les affaires)(?: jointes)?) "
        case = re.search(of + one, text[:5000]) or re.search(one, text[:5000])
    if case and (case[1], int(case[2]), case[3]) == (celex[5], n, year[2:]):
        return "confirmed" if right_date else "unconfirmed"
    # A corrigendum may show its own Official Journal number first.
    cited = celex.startswith("6") and not re.search(rf"(?<!\d){n}\s?[/-]\s?{year[2:]}(?!\d)", text[:5000])
    if not case and not cited and (labelled or forms & set(found[: 2 if "R(" in celex else 1])):
        return "confirmed" if right_date else "unconfirmed"
    reliable = celex.startswith("6") or re.match(r"3\d{4}[RLDF]\d{4}(R\(\d+\))?$", base_celex)
    return "wrong" if reliable and not forms & set(_numbers(doc, r"(?<!\d)\d{1,5}[/-]\d{1,5}(?!\d)")) else "unconfirmed"


def _eu_pdf_identity(celex: str, base_celex: str, dated: str, body: bytes) -> str:
    """Like _eu_identity for the first two pages, but never "wrong": old scans have no text or a poor one."""
    import pdfplumber
    try:
        with pdfplumber.open(io.BytesIO(body)) as pdf:
            text = "\n".join(page.extract_text() or "" for page in pdf.pages[:2])
    except Exception:  # pdfminer raises many kinds of errors on damaged files
        return "unconfirmed"
    page = lxml_html.Element("p")
    page.text = re.sub(r"[^\t\n\x20-\ud7ff\ue000-\ufffd]", " ", text)
    return "confirmed" if _eu_identity(celex, base_celex, dated, page) == "confirmed" else "unconfirmed"


def cmd_eu_versions(a: argparse.Namespace) -> None:
    as_of = _check_date8(a.as_of, "--as-of")
    rows = _eu_consolidated_versions(a.celex)
    if not rows:
        die(f"No consolidated versions found in CELLAR for {a.celex}", EXIT_NOT_FOUND, tool=TOOL)
    if as_of:
        iso_cutoff = _iso_date(as_of)
        rows = _eu_versions_until(rows, iso_cutoff)
        if not rows:
            die(f"No consolidated version of {a.celex} on or before {iso_cutoff}", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        cc = r["cons_celex"]
        print(
            json.dumps(
                {
                    "consolidated_celex": cc,
                    "date": r.get("date") or None,
                    "citation_url": _eurlex_url(cc, a.lang.upper()),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )


def _pick_300_manifestation(body: bytes, base_url: str) -> str | None:
    try:
        doc = lxml_html.fromstring(body)
        hrefs = [urljoin(base_url, h) for h in doc.xpath("//a/@href") if h]
    except Exception:
        hrefs = re.findall(r'https?://[^\s"<>]+', body.decode("utf-8", "replace"))
    for ext in (".xhtml", ".html", ".xml", ".pdf"):
        for u in hrefs:
            if ext in u.lower():
                return u
    return hrefs[0] if hrefs else None


def _eu_fetch(celex: str, base_celex: str, dated: str, lang3: str) -> tuple[tuple[str, bytes, dict[str, str], str] | None, int, str]:
    """`_eu_ask`, once in a run. CELLAR lists consolidated texts that it holds no file of: a comparison needs such a text at several
    places, and asked for it again in all seven formats each time."""
    return run_memo(("eu_fetch", celex, base_celex, dated, lang3.upper()), lambda: _eu_ask(celex, base_celex, dated, lang3))


def _eu_ask(celex: str, base_celex: str, dated: str, lang3: str) -> tuple[tuple[str, bytes, dict[str, str], str] | None, int, str]:
    """The document in the first format CELLAR has: ((format, body, headers, final URL) | None, HTTP error, reason).

    HTTP error is the first answer other than 404 (0 if none): the document may exist although no format was found.
    """
    def check(body: bytes, headers: dict[str, str]) -> str | None:
        if body.lstrip().startswith(b"%PDF"):
            return None
        doc = _html_doc(body, headers)
        if doc is None:
            return "a page without text"
        return f"a page that is not {celex}" if _eu_identity(celex, base_celex, dated, doc) == "wrong" else None

    url = CELLAR_CELEX + quote(celex, safe="")
    error, reason = 0, ""
    for acc in CELLAR_FORMATS:
        # A CELEX number names one published text; changes get a new number, which the SPARQL queries find.
        opts: dict[str, Any] = {"timeout": 120.0, "ttl_s": 86400 * 30, "min_interval_s": 0.3, "fixed": True, "tool": TOOL}
        status, body, headers, final_url = cached_get(
            url, headers={"Accept": acc, "Accept-Language": lang3.lower()}, check=check, **opts
        )
        if status == 300 and body:
            chosen = _pick_300_manifestation(body, final_url)
            if chosen:
                info(f"CELLAR HTTP 300 multiple manifestations; selecting {chosen}", tool=TOOL)
                status, body, headers, final_url = cached_get(chosen, headers={"Accept": acc}, check=check, **opts)
        if status == 200 and body.strip():
            return (acc, body, headers, final_url), 0, ""
        if status == 404:
            reason = " ".join(body[:300].decode("utf-8", "replace").split())
            if reason.endswith("not found."):  # the document itself is unknown: other formats cannot help
                break
        else:
            error = error or status
    return None, error, reason


def _eu_text(celex: str, base: str, dated: str, lang: str) -> str | None:
    def read() -> str | None:
        doc = _eu_page(celex, base, dated, lang)
        return None if doc is None else _eu_lines(doc)

    return run_memo(("eu text", celex, base, dated, lang.upper()), read)  # the annexes of some acts make it megabytes long


def _eu_page(celex: str, base: str, dated: str, lang: str) -> Any | None:
    """The page of a text, None when there is none or only a PDF."""
    got, _, _ = _eu_fetch(celex, base, dated, lang)
    return None if not got or got[1].lstrip().startswith(b"%PDF") else _html_doc(got[1], got[2])


def _eu_lines(doc: Any) -> str:
    """The text of an act line by line, with a heading before its own footnotes: a text without a signature gives no
    other sign that its last article is over. The footnotes of words it inserts elsewhere, (*1), stand inside its articles."""
    notes = [p for p in doc.iter("{*}p", "p") if {"footnote", "oj-note", "note"} & set((p.get("class") or "").split())]
    in_note = {e for p in notes for e in p.iter()}

    def ends_the_act(p: Any) -> bool:
        return all(t.getparent() in in_note for t in p.xpath("following::text()[normalize-space()]"))

    for p in notes:
        if (p.getprevious() is None or p.getprevious() not in notes) and ("*" not in "".join(p.itertext()).strip()[:6] or ends_the_act(p)):
            heading = etree.Element("p")
            heading.text = FOOTNOTES
            p.addprevious(heading)
    text = "\n".join(line for line in (" ".join(t.split()) for t in doc.xpath("//text()")) if line)
    return re.sub(r"\b1\ner\n", "1er ", text)  # "1er janvier" is set with a raised "er"


def corrigendum_block(c: dict[str, Any], text: str) -> str:
    return f"### CORRIGENDUM {c['celex']} ({c['date']}), replaces the wording above where it says so\n{text}"


def _eu_celex_of_ecli(ecli: str) -> str:
    q = _SPARQL_PREFIXES + f"""SELECT DISTINCT ?c WHERE {{ ?w cdm:case-law_ecli ?e ; cdm:resource_legal_id_celex ?c .
  FILTER(STR(?e) = "{re.sub(r"[^A-Z0-9:.]", "", ecli)}") }} LIMIT 20"""
    # Summaries and notices share the ECLI of the ruling; their CELEX carries a suffix such as _SUM.
    found = sorted((r["c"] for r in _cellar_sparql(q, ttl_s=86400)[1]), key=lambda c: (len(c), c))
    if not found:
        die(f"CELLAR knows no document with {ecli}", EXIT_NOT_FOUND, tool=TOOL)
    return found[0]


def cmd_eu_text(a: argparse.Namespace) -> None:
    lang3 = a.lang.upper()
    target_celex = a.celex.strip()
    if target_celex.upper().startswith("ECLI:"):
        target_celex = _eu_celex_of_ecli(target_celex.upper())
    as_of = _law.day_asked(a.as_of) if a.as_of else None
    iso_cutoff = _iso_date(as_of or _law._today8())
    consolidated = re.fullmatch(r"0\d{4}[A-Z].*-(\d{8})", target_celex)
    base_celex = _eu_base_celex(target_celex) if consolidated else target_celex
    corrigendum = "R(" in base_celex
    is_case = base_celex.startswith("6")

    year = re.match(r"[1-9](\d{4})", base_celex)
    act_status, status_text, doc_date = "not_applicable", "", ""
    if as_of or corrigendum or not is_case:
        act_status, status_text, doc_date = _eu_act_status(base_celex, iso_cutoff)
    if as_of and (doc_date > iso_cutoff or (year and as_of[:4] < year[1])):
        die(f"{base_celex} did not exist yet on {as_of}", EXIT_NOT_FOUND, tool=TOOL)
    if as_of and not doc_date:
        info(f"WARNING: CELLAR gives no date for {base_celex}; confirm it existed on {as_of}", tool=TOOL)
    if consolidated and not as_of and iso_cutoff < _iso_date(consolidated[1]):
        act_status, status_text = "not_yet_in_force", f"WORDING NOT YET IN FORCE, starts {_iso_date(consolidated[1])}"
    if act_status not in ("in_force", "not_applicable"):
        info(f"WARNING: {target_celex}: {status_text}", tool=TOOL)

    notes: list[str] = []  # go to stderr and into the file header
    candidates = [target_celex]
    unmerged: list[str] | None = []  # acts whose changes no text of CELLAR holds
    if as_of:
        candidates = [base_celex]
        if act_status != "not_applicable":
            versions = _eu_wordings(base_celex, lang3)
            eligible = _eu_versions_until(versions, iso_cutoff)
            candidates = [r["cons_celex"] for r in eligible] + candidates
            if eligible:
                info(f"Resolved {a.celex} as of {iso_cutoff} -> {candidates[0]}", tool=TOOL)
            else:
                info(f"No consolidated version <= {iso_cutoff}; fetching base act {base_celex} as first published", tool=TOOL)
            if not versions and (unmerged := _eu_amending(base_celex, iso_cutoff)):
                notes.append(f"NOT THE WORDING OF {iso_cutoff}: this is the act as first published, and CELLAR has no text with the later changes. Read the acts that amended it: {', '.join(unmerged)}")
            elif unmerged is None:
                notes.append(f"CHECK: the search for acts that amended {base_celex} failed, and this is the act as first published")
    elif consolidated:
        newer = _eu_versions_until(_eu_consolidated_versions(base_celex), iso_cutoff)
        if newer and newer[0]["date"] > _iso_date(consolidated[1]):
            notes.append(f"NOT THE LATEST WORDING: {newer[0]['cons_celex']} is the version of {newer[0]['date']}")

    # Try the wanted version, then older ones, then the base act, and say so when it is not the wanted one.
    wanted = candidates[0]
    langs: dict[str, tuple[str, list[str]]] | None = None
    wanted_langs = "unknown (the lookup failed)"
    for target_celex in candidates:
        if langs and target_celex in langs and lang3 not in langs[target_celex][1]:
            continue
        version_date = re.search(r"^0.*-(\d{8})$", target_celex)
        consolidated_on = _iso_date(version_date[1]) if version_date else ""
        dated = consolidated_on or (doc_date if corrigendum else "")
        got, error, reason = _eu_fetch(target_celex, base_celex, dated, lang3)
        if got:
            break
        if error:
            die(f"No CELLAR text found for {target_celex} in {lang3} (HTTP {error})", EXIT_UPSTREAM, tool=TOOL)
        if target_celex == wanted:
            if reason.endswith("not found.") and len(candidates) == 1:
                die(f"No CELLAR text found for {wanted}: CELLAR does not know this CELEX number", EXIT_NOT_FOUND, tool=TOOL)
            langs = _eu_languages(candidates)
            if langs is not None:
                wanted_langs = ", ".join(langs.get(wanted, ("", []))[1]) or "none"
    else:
        die(
            f"No CELLAR text found for {wanted} in {lang3}: tried XHTML, HTML and PDF. The translation may be missing; "
            f"try another --lang. Languages with a text: {wanted_langs}",
            EXIT_NOT_FOUND,
            tool=TOOL,
        )

    fallback = None
    dated_wanted = re.search(r"-(\d{8})$", wanted)
    amended = None if is_case or corrigendum or consolidated and not as_of else _eu_amended(base_celex, _iso_date(dated_wanted[1]) if dated_wanted else "")
    if target_celex != wanted and target_celex == base_celex and amended is False:
        # The consolidated versions then only hold corrigenda, and none for this language, or it would have a text.
        info(f"{wanted} has no {lang3} text, but no act had amended {base_celex} by then: the text as first published is that wording", tool=TOOL)
    elif target_celex != wanted:
        fallback = {"wanted": wanted, "delivered": target_celex, "wanted_langs": langs.get(wanted, ("", []))[1] if langs else None}
        notes.append(
            f"NOT THE WORDING OF {iso_cutoff}: {wanted} has no {lang3} text (languages: {wanted_langs}); "
            f"this is {target_celex}" + (", an older version" if consolidated_on else ", the act as first published")
        )
    if not as_of and target_celex == base_celex and amended:
        notes.insert(0, f"NOT TODAY'S WORDING: this is the act as first published, and later acts amended it, so its words and dates can have changed. Add --as-of {iso_cutoff} for the law of today, or the date of the case")
    elif not as_of and target_celex == base_celex and amended is None and base_celex.startswith("3") and not corrigendum:
        notes.insert(0, f"CHECK: the search for acts that amended {base_celex} failed, and this is the act as first published")
    if consolidated_on:
        version_tag = f"consolidated:{consolidated_on}"
    elif corrigendum:
        version_tag = "corrigendum"
    else:  # a base CELEX is the act as first published, without later amendments
        version_tag = "base_act_as_published" if base_celex.startswith(("2", "3", "4")) else "as-requested"

    acc, body, headers, final_url = got
    is_pdf = body.lstrip().startswith(b"%PDF")
    text = ""
    if is_pdf:
        identity = _eu_pdf_identity(target_celex, base_celex, dated, body)
    else:
        # Extract readable text from XHTML cleanly (preserve full legal structure)
        doc = _html_doc(body, headers)
        if doc is None:
            die(f"CELLAR returned a page without text for {target_celex}: {final_url}", EXIT_UPSTREAM, tool=TOOL)
        identity = _eu_identity(target_celex, base_celex, dated, doc)
        text = _eu_lines(doc)
    _warn_identity(identity, target_celex)

    corrigenda: list[dict[str, Any]] | None = None
    printed: list[str] = []
    if not (is_case or corrigendum):
        corrigenda = _eu_corrigenda(base_celex, consolidated_on, text)
        if corrigenda is None:
            notes.append(f"CHECK: the search for corrigenda to {base_celex} failed; this text may contain errors corrected later")
        missing = [c for c in corrigenda or [] if not c["listed_in_text"]]
        if missing:
            mine = [f"{c['celex']} ({c['date']})" for c in missing if not c["langs"] or lang3 in c["langs"]]
            for c in [] if is_pdf else [c for c in missing if not c["langs"] or lang3 in c["langs"]]:
                try:
                    fixed = _eu_text(c["celex"], c["celex"], c["date"] or "", lang3)
                except SystemExit:  # the site has another page under its number: it stays in the list of those to read
                    continue
                if fixed and len(fixed) <= 15000:
                    printed.append(corrigendum_block(c, fixed))
            other = [f"{c['celex']} ({c['date']}: {', '.join(c['langs'])})" for c in missing if c["langs"] and lang3 not in c["langs"]]
            notes.append(
                "CORRIGENDA NOT IN THIS TEXT, read them before citing: "
                + "; ".join(([", ".join(mine)] if mine else []) + ([f"other languages only: {', '.join(other)}"] if other else []))
            )
    for note in notes:
        info(f"WARNING: {target_celex}: {note}", tool=TOOL)

    kind = "corrigendum" if corrigendum else court_kind(target_celex) if is_case else "document" if act_status == "not_applicable" else "law"
    citation_url = _eurlex_url(target_celex, lang3)
    asof_s = f"_asof_{as_of}" if as_of else ""  # the header and act_status belong to that date
    common = {
        "celex": target_celex,
        "jurisdiction": "eu",
        "official": True,
        "lang": lang3,
        "requested_as_of": as_of,
        "act_status": act_status,
        "identity": identity,
        "corrigenda": corrigenda,
        "language_fallback": fallback,
        "amended": amended,
        "unmerged_changes": unmerged,
    }

    if is_pdf:
        fname = safe_filename(f"{target_celex}_{lang3}{asof_s}.pdf")
        write_artifact(
            a.out,
            fname,
            body,
            kind=kind,
            source_url=final_url,
            retrieved_at=headers[RETRIEVED_AT],
            citation_url=citation_url,
            version_or_as_of=version_tag,
            extra={**common, "format": "pdf", "act_status_note": status_text or None},
        )
        return

    md = (
        f"# EU Act {target_celex} ({lang3})\n\n"
        f"- **CELEX:** `{target_celex}`\n"
        f"- **Citation URL (EUR-Lex):** {citation_url}\n"
        f"- **CELLAR Source:** {final_url}\n"
        f"- **Version:** `{version_tag}`\n"
        + (f"- **Act status:** {status_text}\n" if status_text else "")
        + "".join(f"- **WARNING:** {note}\n" for note in notes)
        + "\n---\n\n" + "\n\n".join([text, *printed]) + "\n"
    )
    fname = safe_filename(f"{target_celex}_{lang3}{asof_s}.md")
    write_artifact(
        a.out,
        fname,
        md,
        kind=kind,
        source_url=final_url,
        retrieved_at=headers[RETRIEVED_AT],
        source_bytes=body,
        citation_url=citation_url,
        version_or_as_of=version_tag,
        extra={**common, "format": "markdown_from_html" if acc == "text/html" else "markdown_from_xhtml"},
    )
