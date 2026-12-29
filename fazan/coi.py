"""coi - Country of origin information: search ecoi.net and save reports with their provenance.

ecoi.net (Austrian Red Cross / ACCORD) hosts many reports itself and only links to others; `search` shows which.
ecoi.net is free to use but reserves text and data mining (imprint, `tdm-reservation: 1`): look up what a question
needs, one document at a time. There is no bulk download here on purpose.
"""
from __future__ import annotations

import argparse
import json
from pathlib import PurePosixPath
import re
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit

from fazan import run_cli
from fazan._law import FRESH_S, _check_date8, _html_doc, _iso_date, pdf_text, told_scans
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info, parse_json, safe_filename, write_artifact
from fazan.args import Parser

TOOL = "coi"
ECOI = "https://www.ecoi.net"
ECOI_SEARCH = f"{ECOI}/en/document-search"
MAX_RESULTS = 50
PAUSE_S = 2.0
# Option -> the site's name for that filter, which is also the name of its list of allowed values.
FILTERS = {"country": "country", "type": "documentTypeId", "source": "srcId", "lang": "lang"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BLOCKS = {"p", "div", "li", "ul", "ol", "dl", "dt", "dd", "table", "tr", "blockquote", "pre", "section", "article", "br", "hr"}


def _words(text: str) -> str:
    return " ".join(text.split())


def _ecoi_json(path: str, params: Any, ttl_s: int) -> dict[str, Any]:
    url = f"{ECOI_SEARCH}/{path}"
    status, body, _, _ = cached_get(url, params=params, headers={"Accept": "application/json"}, ttl_s=ttl_s, min_interval_s=PAUSE_S, tool=TOOL)
    if status != 200:
        die(f"ecoi.net HTTP {status} for {url}", EXIT_UPSTREAM, tool=TOOL)
    data = parse_json(body, "ecoi.net", tool=TOOL)
    if not isinstance(data, dict):
        die(f"ecoi.net changed its answer format: {url}", EXIT_UPSTREAM, tool=TOOL)
    return data


def _ecoi_filter(option: str, value: str) -> str:
    """The site's code for a filter value. It answers an unknown code (even KEN for ken) with 0 hits, not an error."""
    rows = _ecoi_json(f"list/{FILTERS[option]}", None, 86400).get("results")
    if not rows:
        die(f"ecoi.net gave no list of values for --{option}", EXIT_UPSTREAM, tool=TOOL)
    want = _words(value).casefold()
    found = [r for r in rows if want in (str(r["id"]).casefold(), _words(r["text"]).casefold(), (r.get("abbr") or "").casefold())]
    found = found or [r for r in rows if want in _words(r["text"]).casefold()]
    if len(found) != 1:
        some = "; ".join(f"{r['id']} = {_words(r['text'])}" for r in (found or rows)[:15])
        die(f"--{option} {value!r} matches {len(found)} entries; use a code or full name, such as: {some}", EXIT_USAGE, tool=TOOL)
    return str(found[0]["id"])


def _ecoi_hit(li: Any) -> dict[str, Any]:
    ecoi_id = li.get("data-ecoi-id")
    about = [_words(p.text_content()) for p in li.xpath('./p[@class="doc-metadata"]')]
    kind, _, language = _words(li.xpath('string(./p[@class="doc-origtitle"]/small)')).strip("()").partition(", ")
    href = li.xpath('string(.//div[contains(@class,"doc-buttons")]/a[contains(concat(" ",normalize-space(@class)," ")," file ")]/@href)')
    url = urljoin(ECOI, href)
    hosted = urlsplit(url).hostname == "www.ecoi.net"
    return {
        "ecoi_id": ecoi_id,
        "title": _words(li.xpath('string(./p[@class="doc-origtitle"]/a)')),
        "published": about[0].partition(" | ")[0] if about else "",
        "publishers": [_words(a.text_content()) for a in li.xpath('./p[@class="doc-metadata"]//span[@class="doc-sources"]/a')],
        "countries": about[1] if len(about) > 1 else "",
        "type": kind,
        "language": language,
        "description": _words(li.xpath("string(./h4)")),
        "url": url,
        "hosted_by_ecoi": hosted,
        "fetch": f"fazan coi ecoi text {ecoi_id}" if hosted else f'fazan sources get "{url}"',
    }


def cmd_ecoi_search(a: argparse.Namespace) -> None:
    if not 1 <= a.limit <= MAX_RESULTS:
        die(f"--limit must be 1 to {MAX_RESULTS}: narrow the search instead of harvesting it", EXIT_USAGE, tool=TOOL)
    if not a.query.strip():
        die("the query is empty", EXIT_USAGE, tool=TOOL)
    params = [("content", a.query)]
    for flag, value, name in (("--from", a.frm, "lower_origPublicationDate"), ("--to", a.to, "upper_origPublicationDate")):
        if value:
            params.append((name, _iso_date(_check_date8(value, flag) or "")))
    if a.sort == "relevance":
        params.append(("sort_by", "_score"))
    for option, name in FILTERS.items():
        params += [(f"{name}[]", _ecoi_filter(option, v)) for v in getattr(a, option) or []]

    shown, page, pages = 0, 1, 1
    while shown < a.limit and page <= pages:
        data = _ecoi_json("search-v2", [*params, ("page", str(page))], FRESH_S)
        doc = _html_doc(str(data.get("content") or "").encode(), {})
        rows = doc.xpath("//li[@data-ecoi-id]") if doc is not None else []
        if not rows:
            said = _words(doc.text_content()) if doc is not None else ""
            if "can not be processed" in said:  # HTTP 200 with 0 hits, as if nothing existed
                die(f"ecoi.net cannot read the query {a.query!r}: check quotes, brackets and AND/OR/NOT", EXIT_USAGE, tool=TOOL)
            if data.get("hits") == 0:
                die(f"ecoi.net found no documents for {a.query!r} with these filters", EXIT_NOT_FOUND, tool=TOOL)
            die(f"ecoi.net changed its result page: {data.get('hits')} hits, none readable", EXIT_UPSTREAM, tool=TOOL)
        for li in rows[: a.limit - shown]:
            print(json.dumps(_ecoi_hit(li), ensure_ascii=False), flush=True)
            shown += 1
        pages = int(data.get("pages") or 1)
        page += 1
    info(f"{shown} of {data.get('hits')} documents shown; ecoi.net also searches synonyms from its thesaurus", tool=TOOL)


def _ecoi_id(text: str) -> str:
    m = re.fullmatch(r"#?(\d+)", text.strip()) or re.match(r"https?://(?:www\.)?ecoi\.net/(?:.*/)?(?:document|dokument|doc|local)/(\d+)\b", text.strip())
    if not m:
        die(f"{text!r} is not an ecoi.net document number or address", EXIT_USAGE, tool=TOOL)
    return m[1]


def _ecoi_meta(doc: Any) -> dict[str, Any]:
    """What the page says about the document. The day is kept only if the page shows one: dc.date turns March 2025 into 1 March."""
    many = lambda name: [_words(v) for v in doc.xpath("//meta[@name=$n]/@content", n=name)]  # noqa: E731
    one = lambda name: next(iter(many(name)), "")  # noqa: E731
    shown = lambda label: _words(doc.xpath("string(//dt[normalize-space()=$l]/following-sibling::dd[1])", l=label))  # noqa: E731
    published = shown("Published:")
    return {
        "ecoi_id": one("dc.identifier"),
        "title": one("dc.title"),
        "publishers": many("dc.creator"),
        "published": published,
        "date": one("dc.date")[: {1: 4, 2: 7}.get(len(published.split()), 10)],
        "countries": one("dc.coverage"),
        "type": shown("Document type:"),
        "language": one("dc.language"),
        "original_url": one("dc.source"),
        "description": one("description"),
    }


def _readable(content: Any) -> str:
    """Every word of the document in order, one block per paragraph: quotations are checked word for word against it."""
    for el in content.iter():
        if el.tag in HEADINGS:
            el.text, el.tail = f"\n## {el.text or ''}", f"\n{el.tail or ''}"
        elif el.tag in BLOCKS:
            el.text, el.tail = f"\n{el.text or ''}", f"\n{el.tail or ''}"
        elif el.tag in ("td", "th"):
            el.tail = f" | {el.tail or ''}"
    lines = (_words(line) for line in content.text_content().split("\n"))
    return "\n\n".join(line for line in lines if line.strip("|# "))


def cmd_ecoi_text(a: argparse.Namespace) -> None:
    ecoi_id = _ecoi_id(a.id)
    page_url = f"{ECOI}/en/document/{ecoi_id}.html"

    def check(body: bytes, headers: dict[str, str]) -> str | None:
        doc = _html_doc(body, headers)
        return None if doc is not None and _ecoi_meta(doc)["ecoi_id"] == ecoi_id else f"a page that is not document {ecoi_id}"

    status, body, headers, final_url = cached_get(page_url, timeout=120.0, ttl_s=FRESH_S, min_interval_s=PAUSE_S, check=check, tool=TOOL)
    if status in (404, 410):
        die(f"ecoi.net has no public document {ecoi_id} (removed, wrong number, or only for logged-in users)", EXIT_NOT_FOUND, tool=TOOL)
    if status != 200:
        die(f"ecoi.net HTTP {status} for {page_url}", EXIT_UPSTREAM, tool=TOOL)
    doc = _html_doc(body, headers)
    meta = _ecoi_meta(doc)
    content = next(iter(doc.xpath('//div[contains(concat(" ",normalize-space(@class)," ")," document-content ")]')), None)
    if content is None:
        die(f"ecoi.net changed its document page: {page_url}", EXIT_UPSTREAM, tool=TOOL)
    # A hosted file is a bare link beside the title; links to files inside a hosted text are part of that text.
    # Only download attachments hosted on www.ecoi.net itself; external links must never inherit ecoi.net provenance.
    files = list(
        dict.fromkeys(
            u
            for h in content.xpath('./a[contains(@href,"/file/local/")]/@href')
            if urlsplit(u := urljoin(ECOI, h)).hostname == "www.ecoi.net"
        )
    )
    for el in content.xpath('./h2[contains(@class,"original-title")]|./p[@class="link"]|./a[contains(@href,"/file/local/")]'):
        el.drop_tree()
    text = _readable(content)

    common: dict[str, Any] = {"citation_url": page_url, "version_or_as_of": meta["date"] or None}
    extra = {k: meta[k] for k in ("ecoi_id", "title", "publishers", "published", "countries", "type", "language", "original_url")}
    head = "\n".join(
        [f"# {meta['title'] or f'ecoi.net document {ecoi_id}'}", ""]
        + [f"- **{label}:** {value}" for label, value in (
            ("Publisher", "; ".join(meta["publishers"])),
            ("Published", meta["published"]),
            ("Countries", meta["countries"]),
            ("Type", meta["type"]),
            ("Language", meta["language"]),
            ("Original address", meta["original_url"]),
            ("Citation URL", page_url),
            ("ecoi.net description (not part of the document)", meta["description"]),
        ) if value]
    )

    def save_text(name: str, words: str, source: bytes, source_url: str, retrieved_at: str, **more: Any) -> None:
        write_artifact(a.out, name, f"{head}\n\n---\n\n{words}\n", kind="document", source_url=source_url, retrieved_at=retrieved_at, source_bytes=source, **common, extra={**extra, **more})

    if text:
        save_text(f"ecoi_{ecoi_id}.md", text, body, final_url, headers[RETRIEVED_AT])
    elif not files:
        original = meta["original_url"]
        die(f"ecoi.net only links to document {ecoi_id}" + (f'; try: fazan sources get "{original}"' if original else ""), EXIT_NOT_FOUND, tool=TOOL)

    for n, url in enumerate(files, 1):
        status, raw, answer, file_url = cached_get(url, timeout=180.0, ttl_s=FRESH_S, min_interval_s=PAUSE_S, tool=TOOL)
        if status != 200 or not raw.strip():
            die(f"ecoi.net HTTP {status} or an empty answer for {url}", EXIT_NOT_FOUND if status in (404, 410) else EXIT_UPSTREAM, tool=TOOL)
        stem = f"ecoi_{ecoi_id}" + (f"_file{n}" if text or len(files) > 1 else "")
        is_pdf = raw.lstrip().startswith(b"%PDF")  # some hosted PDFs have no .pdf in their address
        ext = ".pdf" if is_pdf else PurePosixPath(unquote(urlsplit(url).path)).suffix.lower()
        if not is_pdf and (ext == ".pdf" or raw.lstrip()[:1] == b"<"):
            die(f"ecoi.net answered with a web page instead of the file: {url}", EXIT_UPSTREAM, tool=TOOL)
        name = safe_filename(stem + (ext or ".bin"))
        write_artifact(a.out, name, raw, kind="document", source_url=file_url, retrieved_at=answer[RETRIEVED_AT], **common, extra=extra)
        words = pdf_text(raw, marks=True) if is_pdf else ""
        if words:
            save_text(f"{stem}.md", words, raw, file_url, answer[RETRIEVED_AT], derived_from=name, **told_scans(raw, name))
        else:
            info(f"no text could be read from {name}: " + ("it may be a scan, see `pdf-extract`" if is_pdf else "convert it before quoting it"), tool=TOOL)


def main() -> None:
    ap = Parser(prog="fazan coi", description=__doc__)
    top = ap.add_subparsers(dest="source", required=True)
    ecoi = top.add_parser("ecoi", help="ecoi.net, the COI database of the Austrian Red Cross (ACCORD)")
    es = ecoi.add_subparsers(dest="cmd", required=True)

    p = es.add_parser("search", help="Search the full text of the reports; prints one JSON line per document")
    p.add_argument("query", help='Words, "exact phrases", AND, OR, NOT, wildcard*')
    p.add_argument("--country", action="append", help="ISO3 code or English name (KEN, Peru); repeat for any of several")
    p.add_argument("--type", action="append", help='Document type, e.g. "Response", "National Law", "Periodical Report"')
    p.add_argument("--source", action="append", help="Publisher: abbreviation, name or ecoi.net number (UNHCR, 10981)")
    p.add_argument("--lang", action="append", help="Document language: en, es, French ...")
    p.add_argument("--from", dest="frm", help="Published on or after YYYY-MM-DD")
    p.add_argument("--to", help="Published on or before YYYY-MM-DD")
    p.add_argument("--sort", choices=["date", "relevance"], default="date", help="Newest first (default) or best match first")
    p.add_argument("--limit", type=int, default=10, help=f"At most {MAX_RESULTS} (default 10)")
    p.set_defaults(fn=cmd_ecoi_search)

    p = es.add_parser("text", help="Save one document that ecoi.net hosts: its text, and the PDF if it is one")
    p.add_argument("id", help="Document number (2122621) or its ecoi.net address")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_ecoi_text)

    a = ap.parse_args()
    run_cli(lambda: a.fn(a))


if __name__ == "__main__":
    main()
