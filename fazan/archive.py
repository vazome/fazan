"""Look up past versions of web pages in the Wayback Machine and Arquivo.pt, and save a live public page.

Waits between requests so the Wayback Machine does not block your connection.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from urllib.parse import unquote, urlsplit

import httpx

from fazan import run_cli
from fazan._law import page_text
from fazan._http import (
    RETRIEVED_AT,
    EXIT_CREDS,
    EXIT_NOT_FOUND,
    EXIT_UPSTREAM,
    _cache_key,
    back_off,
    cache_dir,
    cached_get,
    die,
    info,
    make_client,
    now_iso,
    parse_json,
    rate_limit,
    safe_filename,
    write_artifact,
)
from fazan.args import Parser

TOOL = "archive"
WAYBACK_CDX = "https://web.archive.org/cdx/search/cdx"
ARQUIVO_CDX = "https://arquivo.pt/wayback/cdx"
WAYBACK_MIN_INTERVAL_S = 2.6  # <= 23 req/min across all processes


def _option_suffix(changed: dict) -> str:
    """Keeps the plain file name for a plain query and gives each other set of options its own."""
    used = {k: v for k, v in changed.items() if v}
    return "_" + hashlib.sha256(json.dumps(used, sort_keys=True).encode()).hexdigest()[:8] if used else ""


def cmd_cdx(a: argparse.Namespace) -> None:
    params: list[tuple[str, str]] = [
        ("url", a.pattern),
        ("output", "json"),
        ("fl", "timestamp,original,statuscode,mimetype,digest"),
        ("limit", str(a.limit)),
        ("collapse", "digest" if a.all_captures else "urlkey"),
    ]
    if a.subdomains:
        params.append(("matchType", "domain"))
    if a.frm:
        params.append(("from", a.frm))
    if a.to:
        params.append(("to", a.to))
    if not a.all_status:
        params.append(("filter", "statuscode:200"))
    if a.grep:
        params.append(("filter", f"original:.*({a.grep}).*"))
    if a.mime:
        params.append(("filter", f"mimetype:.*({a.mime}).*"))

    status, body, headers, final_url = cached_get(
        WAYBACK_CDX,
        params=params,
        headers={"Accept": "application/json"},
        timeout=90.0,
        ttl_s=86400 if a.to else 3600,
        min_interval_s=WAYBACK_MIN_INTERVAL_S,
        backoff_429_s=65.0,
        no_wait_429=a.no_wait,
        tool=TOOL,
    )
    if status != 200:
        die(f"Wayback CDX HTTP {status}: {body[:200].decode('utf-8', 'replace')}", EXIT_UPSTREAM, tool=TOOL)
    data = parse_json(body, "Wayback CDX", tool=TOOL) if body.strip() else []
    rows = data[1:] if len(data) > 1 else []
    if not rows:
        die(f"No Wayback captures found for {a.pattern!r}", EXIT_NOT_FOUND, tool=TOOL)

    tsv_lines = ["timestamp\toriginal\tstatus\tmimetype\tdigest\traw_url"]
    for row in rows[: a.limit]:
        if len(row) < 5:
            continue
        ts, orig, st, mime, dig = row[:5]
        raw_u = f"https://web.archive.org/web/{ts}id_/{orig}"
        tsv_lines.append(f"{ts}\t{orig}\t{st}\t{mime}\t{dig}\t{raw_u}")

    options = {"grep": a.grep, "mime": a.mime, "limit": a.limit if a.limit != 100 else None,
               "subdomains": a.subdomains, "all_captures": a.all_captures, "all_status": a.all_status}
    fname = safe_filename(f"cdx_{a.pattern}_{a.frm or ''}_{a.to or ''}") + _option_suffix(options) + ".tsv"
    write_artifact(
        a.out,
        fname,
        "\n".join(tsv_lines) + "\n",
        kind="data",
        source_url=final_url,
        retrieved_at=headers[RETRIEVED_AT],
        citation_url=f"https://web.archive.org/web/*/{a.pattern}",
        version_or_as_of=f"{a.frm or 'oldest'}-{a.to or 'newest'}",
        extra={"rows": len(tsv_lines) - 1, "first_capture": rows[0][0], "last_capture": rows[-1][0]},
    )


def _bare_url(url: str) -> str:
    """The URL without the differences that do not make it another page."""
    bare = re.sub(r"^https?://(www\.)?", "", unquote(url.split("#")[0]))
    return re.sub(r"^([^/?]+?):(80|443)(?=[/?]|$)", r"\1", bare).rstrip("/")


def _may_copy(url: str) -> None:
    from fazan.sources import never_kept

    if why := never_kept(url):
        die(why, EXIT_UPSTREAM, tool=TOOL)


def cmd_fetch(a: argparse.Namespace) -> None:
    _may_copy(a.url)
    ts = a.timestamp or "2"
    raw_url = f"https://web.archive.org/web/{ts}id_/{a.url}"
    status, body, headers, final_url = cached_get(
        raw_url,
        timeout=120.0,
        ttl_s=86400 * 30,
        min_interval_s=WAYBACK_MIN_INTERVAL_S,
        backoff_429_s=65.0,
        no_wait_429=a.no_wait,
        tool=TOOL,
    )
    if status not in (200, 404):
        die(f"Wayback fetch HTTP {status}: {raw_url}", EXIT_UPSTREAM, tool=TOOL)
    if status == 404 or not body:
        die(f"Archived capture not found: {raw_url} (HTTP {status})", EXIT_NOT_FOUND, tool=TOOL)
    # Wayback redirects to the nearest capture, and replays redirects of the archived site: record the page served.
    served = re.fullmatch(r"https?://web\.archive\.org/web/(\d{14})id_/(.+)", final_url)
    if not served:
        # cached_get has already stored this answer; drop it, or every retry fails the same way for 30 days.
        (cache_dir() / "http" / f"{_cache_key(raw_url, None, None)}.entry").unlink(missing_ok=True)
        die(f"Wayback did not say which capture it served: {final_url}", EXIT_UPSTREAM, tool=TOOL)
    ts, served_url = served.groups()
    view_url = f"https://web.archive.org/web/{ts}/{served_url}"
    if _bare_url(served_url) != _bare_url(a.url):
        info(f"WARNING: the archived site redirected {a.url} to {served_url}", tool=TOOL)

    ctype = headers.get("content-type", "").lower()
    ext = ".pdf" if "pdf" in ctype else (".json" if "json" in ctype else (".xml" if "xml" in ctype else ".html"))
    host = urlsplit(served_url if "://" in served_url else "https://" + served_url).hostname or "page"
    base_name = safe_filename(f"wb_{ts}_{host}", 100) + "_" + hashlib.sha256(served_url.encode()).hexdigest()[:8]

    write_artifact(
        a.out,
        base_name + ext,
        body,
        kind="page",
        source_url=final_url,
        retrieved_at=headers[RETRIEVED_AT],
        citation_url=view_url,
        version_or_as_of=ts,
        extra={"content_type": ctype, "requested_timestamp": a.timestamp, "requested_url": a.url, "served_url": served_url},
    )

    if a.extract_text and ext == ".html":
        text = "".join(page_text(body)).strip()
        if text:
            md = f"# Archived Page ({ts})\n\n- **Original URL:** {served_url}\n- **Wayback Citation:** {view_url}\n\n---\n\n{text}\n"
            write_artifact(
                a.out,
                base_name + ".md",
                md,
                kind="page",
                source_url=final_url,
                retrieved_at=headers[RETRIEVED_AT],
                citation_url=view_url,
                version_or_as_of=ts,
                source_bytes=body,
                extra={"derived_from": base_name + ext},
            )


def cmd_arquivo(a: argparse.Namespace) -> None:
    status, body, headers, final_url = cached_get(
        ARQUIVO_CDX,
        params={"url": a.url, "output": "json"},
        headers={"Accept": "application/json"},
        timeout=90.0,
        ttl_s=3600,
        min_interval_s=1.0,
        tool=TOOL,
    )
    if status != 200:
        die(f"Arquivo.pt HTTP {status}", EXIT_UPSTREAM, tool=TOOL)
    tsv_lines = ["timestamp\toriginal\tstatus\tmimetype\treplay_url"]
    for line in body.decode("utf-8", "replace").splitlines():
        if not line.strip():
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        ts = d.get("timestamp", "")
        orig = d.get("url", "")
        st = d.get("status", "")
        mime = d.get("mime", "")
        replay = f"https://arquivo.pt/noFrame/replay/{ts}/{orig}"
        tsv_lines.append(f"{ts}\t{orig}\t{st}\t{mime}\t{replay}")
        if len(tsv_lines) - 1 >= a.limit:
            break
    if len(tsv_lines) == 1:
        die(f"No Arquivo.pt captures found for {a.url!r}", EXIT_NOT_FOUND, tool=TOOL)

    write_artifact(
        a.out,
        safe_filename(f"arquivo_{a.url}") + _option_suffix({"limit": a.limit if a.limit != 50 else None}) + ".tsv",
        "\n".join(tsv_lines) + "\n",
        kind="data",
        source_url=final_url,
        retrieved_at=headers[RETRIEVED_AT],
        citation_url=f"https://arquivo.pt/page/search?query={a.url}",
        extra={"rows": len(tsv_lines) - 1},
    )


def cmd_save(a: argparse.Namespace) -> None:
    _may_copy(a.url)
    access, secret = os.environ.get("IA_S3_ACCESS_KEY", "").strip(), os.environ.get("IA_S3_SECRET_KEY", "").strip()
    if not access or not secret:
        die(
            "Wayback Save Page Now requires Internet Archive S3 keys (IA_S3_ACCESS_KEY and IA_S3_SECRET_KEY) "
            f"for reliable use. Set them or save manually in a browser at: https://web.archive.org/save/{a.url}",
            EXIT_CREDS,
            tool=TOOL,
        )
    rate_limit("web.archive.org", WAYBACK_MIN_INTERVAL_S)

    def hide_keys(text: str) -> str:
        return text.replace(secret, "***").replace(access, "***")

    endpoint = "https://web.archive.org/save"
    try:
        # No redirects: a login page reached through one must not count as a saved capture.
        with make_client(timeout=120.0, follow_redirects=False) as client:
            r = client.post(
                endpoint,
                headers={"Accept": "application/json", "Authorization": f"LOW {access}:{secret}"},
                data={"url": a.url, "capture_all": "0"},
            )
    except (httpx.HTTPError, UnicodeError) as exc:
        # The type only: these messages can quote the Authorization header.
        die(f"Wayback Save Page Now request failed: {type(exc).__name__}", EXIT_UPSTREAM, tool=TOOL)
    if r.status_code == 429:
        back_off("web.archive.org", 65.0)
        die("Wayback Save Page Now HTTP 429 (daily/rate limit hit; wait before retrying)", EXIT_UPSTREAM, tool=TOOL)
    if r.status_code != 200:
        die(f"Wayback Save Page Now HTTP {r.status_code}: {hide_keys(r.text)[:240]}", EXIT_UPSTREAM, tool=TOOL)
    data = parse_json(r.content, "Wayback Save Page Now", tool=TOOL)
    job_id = data.get("job_id") if isinstance(data, dict) else None
    if not job_id:
        die(f"Wayback Save Page Now did not accept the URL: {hide_keys(r.text)[:240]}", EXIT_UPSTREAM, tool=TOOL)
    write_artifact(
        a.out,
        safe_filename(f"spn_{job_id}") + ".json",
        hide_keys(r.text),
        kind="data",
        source_url=endpoint,
        retrieved_at=now_iso(),
        citation_url=f"https://web.archive.org/web/*/{a.url}",
        extra={"requested_url": a.url, "job_id": job_id, "capture_status": "submitted"},
    )


def build_parser() -> argparse.ArgumentParser:
    ap = Parser(prog="fazan archive", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("cdx", help="List past captures of a URL in the Wayback Machine")
    p.add_argument("pattern", help="URL or prefix pattern, e.g. 'boe.es/*' or exact URL")
    p.add_argument("--subdomains", action="store_true")
    p.add_argument("--from", dest="frm", help="Start timestamp YYYY or YYYYMMDD")
    p.add_argument("--to", help="End timestamp YYYY or YYYYMMDD")
    p.add_argument("--grep", help="Regex filter on original URL")
    p.add_argument("--mime", help="Regex filter on mimetype (e.g. pdf)")
    p.add_argument("--all-status", action="store_true")
    p.add_argument("--all-captures", action="store_true")
    p.add_argument("--limit", type=int, default=100)
    p.add_argument("--no-wait", action="store_true", help="Exit 4 immediately on HTTP 429 instead of sleeping >=60s")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_cdx)

    p = sub.add_parser("fetch", help="Download an exact archived copy of a page from the Wayback Machine")
    p.add_argument("url", help="Web address to fetch")
    p.add_argument("timestamp", nargs="?", help="Full (YYYYMMDDhhmmss) or partial timestamp; omit for latest")
    p.add_argument("--extract-text", action="store_true", help="Also extract clean Markdown text for HTML captures")
    p.add_argument("--no-wait", action="store_true")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_fetch)

    p = sub.add_parser("arquivo", help="List past captures of a URL in Arquivo.pt")
    p.add_argument("url", help="Web address to look up")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_arquivo)

    p = sub.add_parser("save", help="Save a live public page to the Wayback Machine (needs a free Internet Archive key)")
    p.add_argument("url", help="Public web address to save")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_save)

    return ap


def main() -> None:
    def _run() -> None:
        ap = build_parser()
        a = ap.parse_args()
        a.fn(a)

    run_cli(_run)


if __name__ == "__main__":
    main()
