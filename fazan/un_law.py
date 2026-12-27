"""UN treaty bodies (CESCR, CCPR, CAT, CEDAW...): one document by its symbol, and a search of the UN Digital Library.

Registered as `fazan law un ...` by fazan/law.py. Reads single documents on request, never lists of them.
"""
from __future__ import annotations

import argparse
import io
import re
from typing import Any
from urllib.parse import quote, urlsplit
import zipfile

from lxml import etree

from fazan import _law, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info, safe_filename
from fazan._law import MIN_TEXT, pdf_text, save_document
from fazan.es_sources import _flat, _row
from fazan._law import FRESH_S

TOOL = "law"
ODS = "https://documents.un.org/api/symbol/access"  # Official Document System: answers a symbol with the PDF
TBDB = "https://tbinternet.ohchr.org/_layouts/15/treatybodyexternal/Download.aspx"  # OHCHR's list of files per symbol
JURIS = "https://juris.ohchr.org"
UNDL = "https://digitallibrary.un.org/search"
COMMITTEES = {"CESCR": "E/C.12", **{c: f"{c}/C" for c in ("CCPR", "CAT", "CEDAW", "CERD", "CRC", "CRPD", "CED", "CMW")}}
MAX_XML = 50_000_000  # unpacked size of a Word file's text; more is not a decision

Found = tuple[bytes, str, str, str, str]  # body, file ending, text, address, retrieved_at


def _docx_text(body: bytes) -> str:
    word = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    marks = {f"{word}br": " ", f"{word}cr": " ", f"{word}tab": " ", f"{word}noBreakHyphen": "-"}  # written as tags, not as text
    lines = []
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        for part in ("word/document.xml", "word/footnotes.xml", "word/endnotes.xml"):
            if part not in z.namelist():
                continue
            with z.open(part) as fh:
                raw = fh.read(MAX_XML + 1)
            if len(raw) > MAX_XML:
                continue
            root = etree.fromstring(raw, etree.XMLParser(resolve_entities=False))
            lines += ["".join(marks.get(t.tag) or t.text or "" for t in p.iter(f"{word}t", *marks)) for p in root.iter(f"{word}p")]
    return "\n\n".join(" ".join(line.split()) for line in lines if line.strip())


def _read(body: bytes, headers: dict[str, str]) -> tuple[str, str]:
    """(file ending, text) by the first bytes: Docstore sends .docx files as application/msword named .doc."""
    if body.lstrip().startswith(b"%PDF"):
        return ".pdf", pdf_text(body, marks=True)
    if body.startswith(b"PK\x03\x04"):
        try:
            return ".docx", _docx_text(body)
        except (zipfile.BadZipFile, etree.XMLSyntaxError):
            return ".docx", ""
    if body.startswith(b"\xd0\xcf\x11\xe0"):  # the old binary Word format, which nothing here reads
        return ".doc", ""
    if body.startswith((b"\xff\xfe", b"\xfe\xff")):  # Docstore's HTML is UTF-16 without a charset in its headers
        body, headers = body.decode("utf-16", "replace").encode(), {}
    doc = _law._html_doc(body, headers)
    lines = doc.text_content().splitlines() if doc is not None else []
    return ".html", "\n".join(" ".join(line.split()) for line in lines if line.strip())


def _names(text: str, symbol: str) -> bool:
    """Whether the document header carries the symbol itself (not merely a body citation like 'see E/C.12/...')."""
    pat = r"(?<![\w/])" + r"\s*".join(map(re.escape, symbol)) + r"(?![\w/])"
    head = " ".join(text[:1500].split())
    for m in re.finditer(pat, head[:600], re.I):
        before = head[max(0, m.start() - 30) : m.start()]
        if not re.search(r"\b(?:see|cf\.|citing|para|véase|voir)\b", before, re.I):
            return True
    return False


def _get(url: str, **kw: Any) -> tuple[bytes, dict[str, str], str]:
    status, body, headers, final_url = cached_get(url, timeout=90.0, ttl_s=FRESH_S, min_interval_s=2.0, tool=TOOL, **kw)
    if status != 200 or not body.strip():
        die(f"HTTP {status} or an empty answer for {final_url}", EXIT_UPSTREAM, tool=TOOL)
    return body, headers, final_url


def _ods(symbol: str, lang: str) -> Found | None:
    body, headers, final_url = _get(ODS, params={"s": symbol, "l": lang, "t": "pdf"})
    if body.lstrip().startswith(b"%PDF"):
        return body, *_read(body, headers), final_url, headers[RETRIEVED_AT]
    if urlsplit(final_url).path == "/error":  # its answer, with HTTP 200, to a symbol or language it does not hold
        return None
    die(f"documents.un.org answered with neither a PDF nor its error page: {final_url}", EXIT_UPSTREAM, tool=TOOL)


def _tbdb(symbol: str, lang: str) -> tuple[Found | None, list[str]]:
    """The file in OHCHR's treaty body database, and the languages it has. Holds many decisions of the 1990s that ODS lacks."""
    body, headers, _ = _get(f"{TBDB}?symbolno={quote(symbol, safe='')}&Lang=en")
    doc = _law._html_doc(body, headers)
    files: dict[str, list[str]] = {}
    for tr in doc.xpath("//tr[td]") if doc is not None else []:
        cells = [_flat(td) for td in tr.xpath("./td")]
        code = next((c for c in cells if c in ("en", "es", "fr", "ru", "ar", "zh")), None)
        links = [
            href
            for kind in ("Pdf", "Docx", "Html", "Doc")
            for href in tr.xpath(f'.//a[substring(@id, string-length(@id) - {len(kind) + 2}) = "lnk{kind}"]/@href')
            if href.startswith("https://docstore.ohchr.org/")  # its other links lead back to ODS
        ]
        if code and links and symbol.casefold() in (c.casefold() for c in cells):
            files[code] = links
    if lang not in files:
        return None, sorted(files)
    body, headers, final_url = _get(files[lang][0])
    ext, text = _read(body, headers)
    if ext == ".html" and not _names(text, symbol):
        die(f"docstore.ohchr.org answered with a page that is not {symbol}: {final_url}", EXIT_UPSTREAM, tool=TOOL)
    return (body, ext, text, final_url, headers[RETRIEVED_AT]), sorted(files)


def _case(number: str) -> tuple[str, str, str]:
    """(symbol, title, address) of a case in the OHCHR jurisprudence database."""
    url = f"{JURIS}/casedetails/{number}/en-US"
    body, headers, _ = _get(url)
    doc = _law._html_doc(body, headers)
    title = doc.xpath('//h1[contains(@class,"un-style-page-title")]') if doc is not None else []
    if not title:
        die(f"the jurisprudence database shows no case {number}: {url}", EXIT_NOT_FOUND, tool=TOOL)
    symbol = "".join(_flat(p) for p in doc.xpath('//p[contains(@class,"un-style-detail-symbol")]')[:1])
    if not re.fullmatch(sources.UN_SYMBOL, symbol, re.I):
        die(f"case {number} ({_flat(title[0])}) shows no usable UN symbol ({symbol!r}): open {url}", EXIT_UPSTREAM, tool=TOOL)
    return symbol, _flat(title[0]), url


def cmd_un_text(a: argparse.Namespace) -> None:
    asked = a.id.strip()
    case = re.fullmatch(r"(?:https?://juris\.ohchr\.org/(?:\w+/)?casedetails/)?(\d+)(?:/[\w-]*)?", asked, re.I)
    title = url = None
    if case:
        symbol, title, url = _case(case[1])
    elif re.fullmatch(sources.UN_SYMBOL, asked, re.I):
        symbol = asked
    else:
        die(f"{a.id!r} is neither a treaty body symbol (CEDAW/C/75/D/138/2018) nor a case on {JURIS} (its address or number)", EXIT_USAGE, tool=TOOL)
    symbol = re.sub(r"\b(REV|ADD|CORR)\b", lambda m: m[0].title(), symbol.upper())

    found, languages = _ods(symbol, a.lang), []
    page = f"https://docs.un.org/{a.lang}/{symbol}" if found else f"{TBDB}?symbolno={quote(symbol, safe='')}&Lang={a.lang}"
    if not found or len(found[2]) < MIN_TEXT:  # ODS holds some decisions of the 1990s only as scans
        other, languages = _tbdb(symbol, a.lang)
        found = other if other and (not found or len(other[2]) >= MIN_TEXT) else found
    if not found:
        also = f"; OHCHR has it in: {', '.join(languages)}" if languages else ""
        die(f"neither documents.un.org nor OHCHR's treaty body database has {symbol} in {a.lang!r}{also}. Try another --lang or search {JURIS}", EXIT_NOT_FOUND, tool=TOOL)
    body, ext, text, source_url, retrieved_at = found
    identity = "confirmed" if _names(text, symbol) else "unconfirmed"
    _law._warn_identity(identity, symbol)
    save_document(
        a.out,
        safe_filename(f"UN_{symbol}_{a.lang}"),
        ext,
        body,
        text,
        kind="document",
        title=title or f"UN document {symbol}",
        fields={"id": symbol, "lang": a.lang, "case_title": title, "version_or_as_of": symbol, "identity": identity},
        source_url=source_url,
        retrieved_at=retrieved_at,
        citation_url=url or page,
    )


def cmd_un_search(a: argparse.Namespace) -> None:
    by_hand = f"a person can search the full texts at {JURIS}"
    # The library answers brackets and stray operators with an empty list, so only words and "phrases" are passed on.
    words = [w for w in re.findall(r'"[\w\s.\'/-]+"|[\w.\'/-]+', a.query) if w.lower() not in ("and", "or", "not")]
    if a.state:
        words.append('"' + a.state.replace('"', "") + '"')
    if not words:
        die("give at least one word", EXIT_USAGE, tool=TOOL)
    chosen = [COMMITTEES[a.committee]] if a.committee else list(COMMITTEES.values())
    prefix = "|".join(p.replace("/", r"\/").replace(".", r"\.") for p in chosen)
    query = " and ".join([rf"191__a:/^({prefix})\/.*\/D\//", *words])
    status, body, _, _ = cached_get(UNDL, params={"p": query, "of": "xm", "rg": a.limit}, timeout=90.0, ttl_s=FRESH_S, min_interval_s=5.0, tool=TOOL)
    try:
        root = etree.fromstring(body, etree.XMLParser(resolve_entities=False)) if status == 200 else None
    except etree.XMLSyntaxError:
        root = None
    if root is None:
        die(f"the UN Digital Library gave no result list (HTTP {status}); {by_hand}", EXIT_UPSTREAM, tool=TOOL)
    records = root.findall("{*}record")
    if not records:
        die(f"no catalogue record matched {' + '.join(words)}; this does not show that no decision exists: {by_hand}", EXIT_NOT_FOUND, tool=TOOL)
    total = re.search(rb"Total-Number-Of-Results: (\d+)", body)
    info(
        f"{total[1].decode() if total else '?'} records in the UN Digital Library, {len(records)} shown. It searches the catalogue (title, subjects, state, "
        f"parties), not the decisions, and lacks many before 2000; {by_hand}",
        tool=TOOL,
    )
    for r in records:
        part = lambda tag, code="a": [(s.text or "").strip() for s in r.iterfind(f"{{*}}datafield[@tag='{tag}']/{{*}}subfield[@code='{code}']")]  # noqa: B023, E731
        symbols = part("191")
        if not symbols:
            continue
        _row(
            id=symbols[0],
            all_symbols=symbols,
            title=" ".join(part("245")),
            date=next(iter(part("269")), None),
            notes=" ".join(part("500")),
            subjects=part("650"),
            citation_url=f"https://docs.un.org/en/{symbols[0]}",
            fetch=f'fazan law un text "{symbols[0]}"',
        )


def add_parser(top: Any) -> None:
    un = top.add_parser("un", help="UN treaty bodies (CESCR, CCPR, CAT, CEDAW, CRC...): decisions on complaints and other documents").add_subparsers(dest="cmd", required=True)
    p = un.add_parser("search", help="Search decisions on individual complaints in the UN Digital Library's catalogue (not their full text)")
    p.add_argument("query", help='Words that must all occur, and "exact phrases", in English')
    p.add_argument("--committee", type=str.upper, choices=list(COMMITTEES))
    p.add_argument("--state", help="State party in English, e.g. Spain")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(fn=cmd_un_search)
    p = un.add_parser("text", help="Download one document (official file and its text) by its UN symbol or jurisprudence database case")
    p.add_argument("id", help="CEDAW/C/75/D/138/2018, or https://juris.ohchr.org/casedetails/2483/en-US, or that number")
    p.add_argument("--lang", default="en", choices=["en", "es", "fr"])
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_un_text)
