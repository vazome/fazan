"""Shared HTTP, caching, file-locked rate limiting, and provenance output helpers."""
from __future__ import annotations

import contextlib
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
import sys
import threading
import time
from typing import Any, Callable, Iterator
from urllib.parse import urlsplit
import uuid

import certifi
import httpx

EXIT_OK = 0
EXIT_BLOCKED = 1  # `evidence`: verification blocked, or a rechecked source changed
EXIT_USAGE = 2
EXIT_NOT_FOUND = 3
EXIT_UPSTREAM = 4
EXIT_CREDS = 5

RETRIEVED_AT = "x-retrieved-at"
NO_CACHE = "FAZAN_NO_CACHE"  # set by `fazan evidence recheck`: whatever can change must come from the source now
MANIFEST = "manifest.jsonl"
USER_AGENT = "fazan/0.1 (httpx)"
MAX_PAUSE_S = 3600.0  # longest wait for a host; a stored time further ahead means the clock was moved back


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def cache_dir() -> Path:
    # Per user, not per checkout: git worktrees must share the per-host rate-limit locks.
    d = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "fazan"
    try:
        d.mkdir(parents=True, exist_ok=True)
        (d / ".writable").touch()
    except OSError as exc:
        die(
            f"cannot write to {d} ({exc.strerror}), so nothing was looked up. If an AI agent runs this, its sandbox has to allow this folder and the network: see `fazan doctor`",
            EXIT_UPSTREAM, tool="fazan",
        )
    return d


def die(msg: str, code: int = EXIT_UPSTREAM, *, tool: str = "tool") -> None:
    print(f"[{tool}] ERROR: {msg}", file=sys.stderr)
    raise SystemExit(code)


def info(msg: str, *, tool: str = "tool") -> None:
    print(f"[{tool}] {msg}", file=sys.stderr, flush=True)


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def now_iso() -> str:
    return _iso(datetime.now(timezone.utc))


def safe_filename(name: str, max_len: int = 120) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-")
    cleaned = cleaned or "artifact"
    if len(cleaned) <= max_len:
        return cleaned
    # Two long names that differ only in the part cut off must not overwrite each other.
    return f"{cleaned[: max_len - 9]}_{hashlib.sha256(name.encode()).hexdigest()[:8]}"


def _host_lock(host: str) -> Path:
    locks = cache_dir() / "locks"
    locks.mkdir(parents=True, exist_ok=True)
    return locks / f"{safe_filename(host)}.lock"


def _write_times(fh: Any, next_slot: float, paused_until: float) -> None:
    fh.seek(0)
    fh.truncate()
    fh.write(f"{next_slot:.6f} {paused_until:.6f}")
    fh.flush()


def _read_times(fh: Any) -> tuple[float, float]:
    """(next free request slot, end of the last HTTP 429 pause); older files hold the slot alone."""
    fh.seek(0)
    try:
        slot, paused_until = ([float(x) for x in fh.read().split()] + [0.0, 0.0])[:2]
    except ValueError:
        return 0.0, 0.0
    latest = time.time() + MAX_PAUSE_S
    return slot if slot <= latest else 0.0, paused_until if paused_until <= latest else 0.0


def rate_limit(host: str, min_interval_s: float, *, max_wait_s: float | None = None) -> bool:
    """Wait for this host's next free slot, shared by all processes through a lock file.

    The slot is reserved under the lock but waited for without it. Returns False, without waiting, if it
    is more than max_wait_s away (another process was told to back off).
    """
    while True:
        with _host_lock(host).open("a+", encoding="utf-8") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            slot, paused_until = _read_times(fh)
            now = time.time()
            start = max(now, paused_until, slot if min_interval_s > 0 else 0.0)
            if max_wait_s is not None and start - now > max_wait_s:
                return False
            if min_interval_s > 0:
                _write_times(fh, start + min_interval_s, paused_until)
        if start <= now:
            return True
        if start - now > 10:
            info(f"waiting {int(start - now)}s before the next request to {host}")
        time.sleep(start - now)
        with _host_lock(host).open("a+", encoding="utf-8") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_SH)
            if _read_times(fh)[1] <= time.time():  # no new pause began while this process slept
                return True


def back_off(host: str, seconds: float) -> None:
    """Make every process wait before its next request to host, not only the one that got the HTTP 429."""
    with _host_lock(host).open("a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        slot, paused_until = _read_times(fh)
        _write_times(fh, slot, max(paused_until, time.time() + min(seconds, MAX_PAUSE_S)))


def _retry_after_s(value: str | None) -> float:
    """Seconds asked for by a Retry-After header, given as a number or as an HTTP date; 0 if absent or unreadable."""
    if not value:
        return 0.0
    if value.strip().isdigit():
        return float(value)
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
    except ValueError:
        return 0.0


# Given a body and its headers, says why it cannot be the document asked for, or None.
Check = Callable[[bytes, dict[str, str]], str | None]


def _wrong_content(accept: str, body: bytes) -> str | None:
    """Why an HTTP 200 body cannot be what was asked for, or None. Such bodies must not be cached or saved."""
    head = body[:4096].lstrip().lower()
    if not head:
        return None  # callers report empty results themselves
    if "json" in accept and head.startswith(b"<"):
        return "HTML or XML instead of JSON"
    if "pdf" in accept and "html" not in accept and not body.lstrip().startswith(b"%PDF"):
        return "not a PDF"
    if not head.startswith(b"<"):
        return None  # the marks below may occur as ordinary words in JSON, CSV or plain text
    for mark in (b"<title>just a moment", b"verify you are human", b"cf-challenge", b"awswafintegration", b"request unsuccessful. incapsula"):
        if mark in head:
            return "a block or human-check page"
    return None


def parse_json(body: bytes, what: str, *, tool: str) -> Any:
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError as exc:
        die(f"{what} returned invalid JSON: {exc}", EXIT_UPSTREAM, tool=tool)


def _read_cache(entry: Path, ttl_s: int, accept: str, check: Check | None) -> tuple[int, bytes, dict[str, str], str] | None:
    """A cached answer, or None if it is absent, too old, damaged or not what was asked for."""
    try:
        head, _, body = entry.read_bytes().partition(b"\n")
        meta = json.loads(head)
        age = time.time() - datetime.fromisoformat(meta["retrieved_at"]).timestamp()
        if not 0 <= age <= ttl_s or hashlib.sha256(body).hexdigest() != meta["sha256"] or not body.strip():
            return None
        if _wrong_content(accept, body) or (check and check(body, meta["headers"])):
            return None
        return meta["status"], body, {**meta["headers"], RETRIEVED_AT: meta["retrieved_at"]}, meta["final_url"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def ssl_context(*, fnmt: bool = False, rsa_exchange: bool = False) -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=certifi.where())
    if fnmt:
        ctx.load_verify_locations(cafile=repo_root() / "fazan" / "certs" / "fnmt-chain.pem")
    if rsa_exchange:  # one more cipher; the certificate checks and the security level stay as they are
        ctx.set_ciphers(":".join([*(c["name"] for c in ctx.get_ciphers() if c["protocol"] != "TLSv1.3"), "AES256-SHA"]))
    return ctx


def make_client(timeout: float = 60.0, follow_redirects: bool = True, on_redirect: Callable[[str], None] | None = None) -> httpx.Client:
    def redirected(answer: httpx.Response) -> None:
        if on_redirect and answer.has_redirect_location:
            on_redirect(str(answer.request.url.join(answer.headers["location"])))

    return httpx.Client(
        event_hooks={"response": [redirected]},
        timeout=httpx.Timeout(timeout, connect=20.0),
        follow_redirects=follow_redirects,
        headers={"User-Agent": USER_AGENT},
        verify=ssl_context(),
        # Some .gob.es servers omit FNMT's intermediate. httpx picks the mount per request, so after a redirect
        # the new host is verified with its own context.
        # shortcut: requests to these hosts ignore HTTPS_PROXY, pass proxy= to the transports if one is ever needed.
        mounts={
            "https://*.gob.es": httpx.HTTPTransport(verify=ssl_context(fnmt=True)),
            # The DOGC's file server has a valid certificate but offers only AES256-SHA, which Python leaves out by default.
            "https://portaldogc.gencat.cat": httpx.HTTPTransport(verify=ssl_context(rsa_exchange=True)),
        },
    )


def _cache_key(url: str, params: Any, headers: dict[str, str] | None, *, method: str = "GET", json_body: Any = None) -> str:
    payload = json.dumps(
        {
            "method": method,
            "url": url,
            "params": params if isinstance(params, list) else sorted((params or {}).items()),
            "json_body": json_body,
            "headers": sorted((headers or {}).items()),
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def cached_get(
    url: str,
    *,
    params: Any = None,
    json_body: Any = None,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 60.0,
    ttl_s: int = 0,
    min_interval_s: float = 0.0,
    follow_redirects: bool = True,
    retries: int = 2,
    backoff_429_s: float = 60.0,
    no_wait_429: bool = False,
    check: Check | None = None,
    on_redirect: Callable[[str], None] | None = None,
    fixed: bool = False,
    tool: str = "tool",
) -> tuple[int, bytes, dict[str, str], str]:
    """HTTP GET with optional disk cache, shared per-host rate limit, and 429 backoff.

    The returned headers carry RETRIEVED_AT: when the body really came from the server, also on a cache hit.
    fixed marks a document that never changes under its address; it may come from the cache even in a recheck.
    on_redirect is told each address the site sends us on to, before it is opened, and may end the run.
    An HTTP 200 body that check gives a reason against ends the run (exit 4) and is never cached.
    body is POSTed as it is. It may hold a password, so its answer is never cached; use it only for read-only questions.
    """
    accept = next((v for k, v in (headers or {}).items() if k.lower() == "accept"), "")
    if body is not None or (os.environ.get(NO_CACHE) and not fixed):
        ttl_s = 0
    entry: Path | None = None
    if ttl_s > 0:
        # One file holds the metadata line and the body, so parallel writers cannot mix two answers.
        method = "GET" if json_body is None else "POST"
        entry = cache_dir() / "http" / f"{_cache_key(url, params, headers, method=method, json_body=json_body)}.entry"
        entry.parent.mkdir(parents=True, exist_ok=True)
        hit = _read_cache(entry, ttl_s, accept, check)
        if hit:
            return hit

    host = urlsplit(url).hostname or "default"
    last_err: str | None = None
    for attempt in range(retries + 1):
        # Allow the normal queue, but do not sit out another process's 429 pause with --no-wait.
        if not rate_limit(host, min_interval_s, max_wait_s=30.0 if no_wait_429 else None):
            die(f"{host} is in a rate-limit pause started by another process", EXIT_UPSTREAM, tool=tool)
        try:
            with make_client(timeout=timeout, follow_redirects=follow_redirects, on_redirect=on_redirect) as client:
                if body is not None:
                    r = client.post(url, params=params, headers=headers, content=body)
                elif json_body is None:
                    r = client.get(url, params=params, headers=headers)
                else:
                    r = client.post(url, params=params, headers=headers, json=json_body)
        except httpx.HTTPError as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            if attempt < retries:
                time.sleep(min(10.0, 2.0 ** (attempt + 1)))
                continue
            die(f"HTTP request failed for {url}: {last_err}", EXIT_UPSTREAM, tool=tool)

        if r.status_code == 429:
            retry_after = r.headers.get("retry-after")
            wait = max(_retry_after_s(retry_after), backoff_429_s)
            back_off(host, wait)  # rate_limit waits for it before the retry
            if no_wait_429 or attempt >= retries or wait > MAX_PAUSE_S:
                die(f"HTTP 429 rate-limited by {host} (back off >= {int(wait)}s)", EXIT_UPSTREAM, tool=tool)
            info(f"HTTP 429 from {host}; backing off {int(wait)}s", tool=tool)
            continue

        if r.status_code in (502, 503, 504) and attempt < retries:
            time.sleep(min(15.0, 2.0 ** (attempt + 1)))
            continue

        resp_headers = {k.lower(): v for k, v in r.headers.items()}
        final_url = str(r.url)
        retrieved_at = now_iso()
        problem = None
        if r.status_code == 200:
            problem = _wrong_content(accept, r.content) or (check(r.content, resp_headers) if check else None)
        if problem:
            die(f"{host} answered HTTP 200 with {problem}: {final_url}", EXIT_UPSTREAM, tool=tool)
        if entry is not None and r.status_code == 200 and r.content.strip():
            meta = {
                "status": r.status_code,
                "headers": resp_headers,
                "final_url": final_url,
                "retrieved_at": retrieved_at,
                "sha256": hashlib.sha256(r.content).hexdigest(),
            }
            tmp = entry.with_name(f".{entry.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp")
            tmp.write_bytes(json.dumps(meta).encode("utf-8") + b"\n" + r.content)
            os.replace(tmp, entry)
        return r.status_code, r.content, {**resp_headers, RETRIEVED_AT: retrieved_at}, final_url

    die(f"Exhausted retries for {url}: {last_err}", EXIT_UPSTREAM, tool=tool)
    raise AssertionError("unreachable")


def cached_post_json(url: str, payload: Any, **how: Any) -> tuple[int, bytes, dict[str, str], str]:
    """A read-only question sent as a JSON POST, with the cache, rate limit and retries of cached_get. Never for a request that changes something."""
    if payload is None:
        die("cached_post_json requires a JSON payload", EXIT_USAGE, tool=how.get("tool", "tool"))
    return cached_get(url, json_body=payload, **how)


@contextlib.contextmanager
def manifest_lock(folder: Path) -> Iterator[None]:
    """Hold a folder's manifest while its files are written or read together with it."""
    try:
        fh = os.open(folder, os.O_RDONLY)
    except OSError as exc:  # going on without the lock could pair a file with another file's record
        die(f"cannot lock {folder}: {exc.strerror}. The folder must be readable", EXIT_UPSTREAM)
    try:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fh)


# What a saved file is. The writer knows, and `evidence` must not have to guess it from the other fields.
KINDS = (
    "law",  # the text of an act, with its status and dates
    "comparison",  # `fazan law ... applicable`
    "corrigendum",
    "judgment",
    "document",  # an official text that is neither law nor judgment: reports, decisions of bodies, motions
    "data",  # figures, lists, metadata
    "page",  # an address saved as it came: nobody checked what it holds
)


def write_artifact(
    out_dir: str | Path,
    filename: str,
    content: bytes | str,
    *,
    kind: str,
    source_url: str,
    retrieved_at: str,
    source_bytes: bytes | None = None,
    citation_url: str | None = None,
    version_or_as_of: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Atomically write an artifact file and emit a compact 1-line JSON provenance record.

    Pass source_bytes when content is derived from a download, so the record also hashes the original.
    """
    if kind not in KINDS or "kind" in (extra or {}):
        raise ValueError(f"unknown kind of file: {kind!r}")
    dest_dir = Path(out_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / filename
    raw = content.encode("utf-8") if isinstance(content, str) else content
    tmp = dest.with_name(f".{dest.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp")

    record: dict[str, Any] = {
        "path": str(dest),
        "kind": kind,
        "source_url": source_url,
        "citation_url": citation_url or source_url,
        "retrieved_at": retrieved_at,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "version_or_as_of": version_or_as_of,
        "bytes": len(raw),
    }
    if source_bytes is not None:
        record["source_sha256"] = hashlib.sha256(source_bytes).hexdigest()
    if extra:
        record.update(extra)
    # The command lets `fazan evidence recheck` ask the same question again. asked_at is not retrieved_at when the text came
    # from the cache: a question about "today" is recognised by the day it was asked.
    line = json.dumps({"file": filename, "asked_at": now_iso(), "command": [Path(sys.argv[0]).stem, *sys.argv[1:]], **record}, ensure_ascii=False)
    # File and record change under one lock, so the newest record always describes the file that is there.
    with manifest_lock(dest_dir), (dest_dir / MANIFEST).open("a", encoding="utf-8") as fh:
        tmp.write_bytes(raw)
        os.replace(tmp, dest)
        fh.write(line + "\n")
    print(json.dumps(record, ensure_ascii=False), flush=True)
    return record
