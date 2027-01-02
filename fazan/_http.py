"""Shared HTTP, caching, file-locked rate limiting, and provenance output helpers."""
from __future__ import annotations

import atexit
import contextlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import functools
import hashlib
import http.cookiejar
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import ssl
import sys
import threading
import time
import traceback
from typing import Any, Callable, Iterator
from urllib.parse import quote, quote_plus, urlsplit
import uuid

import certifi
import httpcore
import httpx

import fazan
from fazan import receipt
from fazan._lock import lock

EXIT_OK = 0
EXIT_BLOCKED = 1  # `evidence`: verification blocked, or a rechecked source changed
EXIT_USAGE = 2
EXIT_NOT_FOUND = 3
EXIT_UPSTREAM = 4
EXIT_CREDS = 5
EXIT_INTERNAL = 6  # an error in Fazan itself; none of the others may be read into it, least of all that a site failed

RETRIEVED_AT = "x-retrieved-at"
NO_CACHE = "FAZAN_NO_CACHE"  # set by `fazan evidence recheck`: whatever can change must come from the source now
OWN_LIST = "x-fazan-certificate-list"  # on an answer whose certificate only the list of the user's environment knows: the names of the variables
MANIFEST = "manifest.jsonl"
MANIFEST_LOCK = ".manifest.lock"
USER_AGENT = "fazan/0.1 (httpx)"
MAX_PAUSE_S = 3600.0  # longest wait for a host; a stored time further ahead means the clock was moved back
MAX_CLOSED_S = 86400.0  # longest time a host is left alone because it said how long it is out of service
SHORT_WAIT_S = 60.0  # a site that is back within this time is waited for, as after an HTTP 429 without a time; for a longer time the run ends
TURN_S = 60.0  # longest wait for another process that is fetching the same document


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


@dataclass
class Call:
    """What a command gives back to another part of Fazan that runs it in this process, instead of printing it."""

    records: list[dict[str, Any]] = field(default_factory=list)
    said: list[str] = field(default_factory=list)  # its warnings and errors, in order, also when it worked
    code: int = EXIT_OK
    error: str = ""  # why it failed
    command: list[str] = field(default_factory=list)  # for the record of a saved file
    no_cache: bool = False
    echo: bool = False  # its warnings are printed too, as they come
    offline: bool = False  # only pages that this run has fetched, or the cache holds: anything else ends the call


class _Context(threading.local):
    call: Call | None = None
    run_state: _RunState | None = None


_CTX = _Context()


@contextlib.contextmanager
def capture_call(command: list[str], *, no_cache: bool = False, echo: bool = False, offline: bool = False) -> Iterator[Call]:
    """Collect what this thread, and the workers it starts through with_ctx, would print."""
    prev = _CTX.call, _CTX.run_state
    _CTX.call = call = Call(command=command, no_cache=no_cache, echo=echo, offline=offline)
    try:
        yield call
    finally:
        _CTX.call, _CTX.run_state = prev


def call_apart() -> contextlib.AbstractContextManager[Call]:
    """For a question asked ahead of its need: what it says goes nowhere, and it may do no more than the call it belongs to."""
    now = _CTX.call
    return capture_call([], no_cache=bool(now and now.no_cache), offline=bool(now and now.offline))


def call_command(command: list[str], run: Callable[[], None], **how: bool) -> Call:
    """Run a command in this process: its records, everything it said, and the error that really ended it."""
    with capture_call(command, **how) as call:
        try:
            run()
        except SystemExit as exc:
            call.code = exc.code if isinstance(exc.code, int) else EXIT_BLOCKED if exc.code else EXIT_OK
            if call.code:
                call.error = exc.reason if isinstance(exc, Stop) else f"exit {call.code}"
        except BrokenPipeError:  # the reader of the screen has gone, as after `| head`: no fault of ours
            raise
        except Exception as exc:
            at = [f for f in traceback.extract_tb(exc.__traceback__) if Path(f.filename).parent == Path(__file__).parent][-1]
            call.code, call.error = EXIT_INTERNAL, f"{OWN_FAULT}: {type(exc).__name__}: {exc} ({Path(at.filename).name}:{at.lineno})"
            call.said.append(call.error)
    return call


def with_ctx(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Propagate thread-local capture_call and run_cache context into child worker threads."""
    snap = _CTX.call, _CTX.run_state
    if snap == (None, None):
        return fn

    def wrapped(*args: Any, **kwargs: Any) -> Any:
        prev = _CTX.call, _CTX.run_state
        _CTX.call, _CTX.run_state = snap
        try:
            return fn(*args, **kwargs)
        finally:
            _CTX.call, _CTX.run_state = prev

    return wrapped


OWN_FAULT = "ERROR IN FAZAN ITSELF, which says nothing about the law or its site"


class Stop(SystemExit):
    """The end of a command, with the reason: a caller may go on without it, and then a later error is the real one."""

    def __init__(self, code: int, reason: str) -> None:
        super().__init__(code)
        self.reason = reason


def _say(line: str) -> None:
    if _CTX.call:
        _CTX.call.said.append(line)
    if not _CTX.call or _CTX.call.echo:
        receipt.note(line)
        print(line, file=sys.stderr, flush=True)


def die(msg: str, code: int = EXIT_UPSTREAM, *, tool: str = "tool") -> None:
    line = f"[{tool}] ERROR: {msg}"
    _say(line)
    raise Stop(code, line)


def info(msg: str, *, tool: str = "tool") -> None:
    _say(f"[{tool}] {msg}")


def emit(record: dict[str, Any]) -> None:
    """One result of a command: a line of JSON on the screen, or a record for the caller."""
    if _CTX.call:
        _CTX.call.records.append(record)
    else:
        print(json.dumps(record, ensure_ascii=False), flush=True)


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def now_iso() -> str:
    return _iso(datetime.now(timezone.utc))


def safe_filename(name: str, max_len: int = 120) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-")
    cleaned = cleaned or "artifact"
    if os.name == "nt" and cleaned.partition(".")[0].upper() in (
        "CON", "PRN", "AUX", "NUL", *(f"{port}{n}" for port in ("COM", "LPT") for n in range(10)),
    ):
        cleaned = "_" + cleaned
    if len(cleaned) <= max_len:
        return cleaned
    # Two long names that differ only in the part cut off must not overwrite each other.
    return f"{cleaned[: max_len - 9]}_{hashlib.sha256(name.encode()).hexdigest()[:8]}"


def _host_lock(host: str) -> Path:
    locks = cache_dir() / "locks"
    locks.mkdir(parents=True, exist_ok=True)
    return locks / f"{safe_filename(host)}.lock"


def _write_times(fh: Any, next_slot: float, paused_until: float, closed_until: float) -> None:
    fh.seek(0)
    fh.truncate()
    fh.write(f"{next_slot:.6f} {paused_until:.6f} {closed_until:.6f}")
    fh.flush()


def _read_times(fh: Any) -> tuple[float, float, float]:
    """(next free request slot, end of the last pause, end of the time the site said it is out of service); older files hold fewer."""
    fh.seek(0)
    try:
        slot, paused_until, closed_until = ([float(x) for x in fh.read().split()] + [0.0, 0.0, 0.0])[:3]
    except ValueError:
        return 0.0, 0.0, 0.0
    now = time.time() + 1  # the numbers were rounded when they were written
    return (slot if slot <= now + MAX_PAUSE_S else 0.0, paused_until if paused_until <= now + MAX_PAUSE_S else 0.0,
            closed_until if closed_until <= now + MAX_CLOSED_S else 0.0)


def rate_limit(host: str, min_interval_s: float, *, max_wait_s: float | None = None, tool: str = "tool") -> bool:
    """Wait for this host's next free slot, shared by all processes through a lock file.

    The slot is reserved under the lock but waited for without it. Returns False, without waiting, if it
    is more than max_wait_s away (another process was told to back off). Ends the run (exit 4) while the
    site is out of service by its own word.
    """
    while True:
        with _host_lock(host).open("a+", encoding="utf-8") as fh:
            lock(fh.fileno())
            slot, paused_until, closed_until = _read_times(fh)
            now = time.time()
            if closed_until > now:
                again = datetime.fromtimestamp(closed_until, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                die(f"{host} is out of service and asked programs to come back after {again} UTC. Nothing was asked. Try again then", EXIT_UPSTREAM, tool=tool)
            start = max(now, paused_until, slot if min_interval_s > 0 else 0.0)
            if max_wait_s is not None and start - now > max_wait_s:
                return False
            if min_interval_s > 0:
                _write_times(fh, start + min_interval_s, paused_until, closed_until)
        if start <= now:
            return True
        if start - now > 10:
            info(f"waiting {int(start - now)}s before the next request to {host}")
        time.sleep(start - now)
        with _host_lock(host).open("a+", encoding="utf-8") as fh:
            lock(fh.fileno(), shared=True)
            if max(_read_times(fh)[1:]) <= time.time():  # no new pause began while this process slept
                return True


def back_off(host: str, seconds: float, *, closed: bool = False) -> None:
    """Make every process wait before its next request to host, not only the one that was told to.

    closed: the site named a long time, so other runs end with a message in place of waiting for it.
    """
    with _host_lock(host).open("a+", encoding="utf-8") as fh:
        lock(fh.fileno())
        slot, paused_until, closed_until = _read_times(fh)
        if closed:
            closed_until = max(closed_until, time.time() + min(seconds, MAX_CLOSED_S))
        else:
            paused_until = max(paused_until, time.time() + min(seconds, MAX_PAUSE_S))
        _write_times(fh, slot, paused_until, closed_until)


def _take_turn(req_key: str, host: str, tool: str) -> Any:
    """The lock on one document, so that several processes that miss it in the cache send one request. None after TURN_S: then fetch it too."""
    path = _host_lock(req_key).with_suffix(".turn")
    fh, began, said = path.open("a+", encoding="utf-8"), time.monotonic(), False
    while True:
        try:
            lock(fh.fileno(), wait=False)
            return fh
        except BlockingIOError:
            waited = time.monotonic() - began
        except BaseException:
            fh.close()
            raise
        if waited > TURN_S:
            fh.close()
            return None
        if waited > 10 and not said:
            info(f"another run is fetching the same document from {host}; waiting for it", tool=tool)
            said = True
        time.sleep(0.05)


def _end_turn(fh: Any) -> None:
    """Whoever still waits on the removed file gets its lock, and looks in the cache first."""
    try:
        # Windows cannot unlink a file held by a waiter. Keep its lock file for the next run.
        if os.name != "nt":
            Path(fh.name).unlink(missing_ok=True)
    finally:
        fh.close()


def _take_quota(host: str, most: int, window_s: float, tool: str) -> None:
    """Count one request to a host that allows only so many in a time, for all processes together; end the run when none is left."""
    with _host_lock(f"{host}.quota").open("a+", encoding="utf-8") as fh:
        lock(fh.fileno())
        fh.seek(0)
        now = time.time()
        try:
            used = [t for t in map(float, fh.read().split()) if now - window_s < t <= now]
        except ValueError:
            used = []
        if len(used) >= most:
            die(f"{host} allows {most} requests in {int(window_s // 3600)} h, and they are used up: nothing was asked. "
                f"The next one is free in {int((used[-most] + window_s - now) // 60) + 1} min", EXIT_UPSTREAM, tool=tool)
        fh.seek(0)
        fh.truncate()
        fh.write(" ".join(map(repr, [*used, now])))  # not rounded: a time rounded up would lie in the future and not count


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
        if own := meta["headers"].get(OWN_LIST):
            if not _own_lists():  # who trusts the public list alone does not get what came over another one
                return None
            _OWN_LIST_USED.add(own)
        return meta["status"], body, {**meta["headers"], RETRIEVED_AT: meta["retrieved_at"]}, meta["final_url"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _replace_cache(tmp: Path, entry: Path) -> None:
    """Keep the replacement atomic while a Windows reader closes the old entry."""
    for attempt in range(21):
        try:
            os.replace(tmp, entry)
            return
        except PermissionError as exc:
            # MoveFileEx may report access denied or a sharing violation for an open file.
            if getattr(exc, "winerror", None) not in (5, 32) or attempt == 20:
                raise
            time.sleep(0.05)


_OWN_LIST_USED: set[str] = set()  # by a connection of this run


@functools.lru_cache(maxsize=None)
def _own_lists() -> tuple[tuple[str, str, str], ...]:
    """(variable, file, folder) of the certificate lists that the user, or the sandbox that runs this for them, names in the standard variables, as
    curl and Python read them. A sandbox or a company whose proxy opens each connection has a certificate of its own, and names it there. Whoever can set
    them could as well set the proxy or replace this program."""
    out = []
    for variable, file, folder in (("SSL_CERT_FILE", os.environ.get("SSL_CERT_FILE", ""), ""), ("SSL_CERT_DIR", "", os.environ.get("SSL_CERT_DIR", ""))):
        if not file and not folder:
            continue
        try:
            if folder and not any(Path(part).is_dir() for part in folder.split(os.pathsep)):
                raise OSError("it is no folder")
            ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(cafile=file or None, capath=folder or None)
            out.append((variable, file, folder))
        except (OSError, ValueError) as exc:  # an SSLError is an OSError
            info(f"WARNING: the certificate list that {variable} names cannot be read, and is left out: {exc}", tool="fazan")
    return tuple(out)


@functools.lru_cache(maxsize=None)
def _public_list() -> frozenset[bytes]:
    return frozenset(ssl.create_default_context(cafile=certifi.where()).get_ca_certs(binary_form=True))


def _publicly_trusted(tls: Any) -> bool:
    """Whether the certificate of a connection ends in one of the public list. A connection that cannot tell counts as not."""
    try:
        root = getattr(tls, "_sslobj", tls).get_verified_chain()[-1]  # httpcore gives the inner object, which Python 3.12 has too
        return root.public_bytes(2) in _public_list()  # 2: as DER
    except (AttributeError, IndexError, TypeError, ValueError, ssl.SSLError):
        return False


def _note_list(answer: httpx.Response) -> None:
    """Mark an answer that came over a connection which only a list of the environment vouches for."""
    answer.headers.pop(OWN_LIST, None)  # ours alone to say
    stream = answer.extensions.get("network_stream")
    tls = stream.get_extra_info("ssl_object") if stream else None
    if (own := _own_lists()) and tls is not None and not _publicly_trusted(tls):
        answer.headers[OWN_LIST] = " and ".join(variable for variable, *_ in own)
        _OWN_LIST_USED.add(answer.headers[OWN_LIST])


def certificate_fault(exc: Exception, host: str) -> str:
    """What to do when the certificate of a site was not accepted, "" for any other failure."""
    if "CERTIFICATE_VERIFY_FAILED" not in str(exc):
        return ""
    own = " and ".join(variable for variable, *_ in _own_lists())
    return (
        f"the certificate of {host} was not accepted, so nothing was downloaded ({re.sub(r'.*certificate verify failed: ', '', str(exc)).partition(' (_ssl')[0]}). "
        f"Trusted are the public list{f' and the one of {own}' if own else ''}. "
        "The sandbox of an AI agent and the proxy of a company can put a certificate of their own in the place of the site's. Then run this command outside the sandbox, if the user allows it, "
        "or let the user name the certificate of that proxy in SSL_CERT_FILE. If there is no such proxy, do not trust this connection. The check cannot be switched off"
    )


@functools.lru_cache(maxsize=None)
def ssl_context(*, fnmt: bool = False, rsa_exchange: bool = False, own: tuple[tuple[str, str, str], ...] = ()) -> ssl.SSLContext:
    """own: more lists to trust, beside the public one."""
    ctx = ssl.create_default_context(cafile=certifi.where())
    for _, file, folder in own:
        ctx.load_verify_locations(cafile=file or None, capath=folder or None)
    if fnmt:
        ctx.load_verify_locations(cafile=repo_root() / "fazan" / "certs" / "fnmt-chain.pem")
    if rsa_exchange:  # one more cipher; the certificate checks and the security level stay as they are
        ctx.set_ciphers(":".join([*(c["name"] for c in ctx.get_ciphers() if c["protocol"] != "TLSv1.3"), "AES256-SHA"]))
    return ctx


def is_public(address: str) -> bool:
    """Whether a numeric address is one of the open internet. IPv6 forms that carry an IPv4 address are judged by that one too."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        inner = ip.ipv4_mapped or ip.sixtofour or (ip.teredo or [None, None])[1]
        if ip in ipaddress.ip_network("64:ff9b::/96"):  # the way of an IPv6 network to IPv4
            inner = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if inner is not None:
            return is_public(str(inner))
    return ip.is_global and not ip.is_multicast


def foreign_fault(url: str) -> str:
    """Why an address that somebody else wrote is not opened, or "". Where its name leads is checked again when connecting."""
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname, parts.port
    except ValueError:
        return "it is not a web address"
    if parts.scheme != "https":
        return "only https addresses are opened"
    if not host or re.search(r"[\s\\]", url):
        return "it is not a web address"
    if parts.username is not None or parts.password is not None:
        return "it carries a name or a password"
    return ""


class _PublicOnly(httpcore.SyncBackend):
    """Connects to the open internet only. The name is looked up once and the connection goes to the address that was checked, so
    that a second look-up cannot lead elsewhere. The certificate is still checked against the name."""

    def connect_tcp(self, host: str, port: int, timeout: float | None = None, local_address: str | None = None, socket_options: Any = None) -> httpcore.NetworkStream:
        try:
            places = list(dict.fromkeys(str(row[4][0]) for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
        except (OSError, UnicodeError) as exc:
            raise httpcore.ConnectError(f"{host} has no address: {exc}") from exc
        if inside := next((p for p in places if not is_public(p)), None):
            die(f"{host} leads to {inside}, which is not on the open internet: it was not opened", EXIT_UPSTREAM)
        failed: Exception = httpcore.ConnectError(f"{host} has no address")
        for place in places:
            try:
                return super().connect_tcp(place, port, timeout, local_address, socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                failed = exc
        raise failed


def _transport(context: ssl.SSLContext, foreign: bool) -> httpx.HTTPTransport:
    transport = httpx.HTTPTransport(verify=context)
    if foreign:
        if not hasattr(transport._pool, "_network_backend"):  # httpx has no public place for it; without it nothing is checked
            raise RuntimeError("this version of httpx cannot be told which addresses to refuse")
        transport._pool._network_backend = _PublicOnly()
    return transport


# These serve every page over HTTPS too, and yet send an HTTPS request on to an address without it, where anybody on the way could change the text.
_ALSO_SECURE = frozenset({"publications.europa.eu"})


def make_client(timeout: float = 60.0, follow_redirects: bool = True, on_redirect: Callable[[str], None] | None = None, foreign: bool = False) -> httpx.Client:
    def redirected(answer: httpx.Response) -> None:
        if not answer.has_redirect_location:
            return
        asked, to = answer.request.url, answer.request.url.join(answer.headers["location"])
        if to.scheme == "http" and asked.scheme == "https" and to.host == asked.host and to.host in _ALSO_SECURE:
            to = to.copy_with(scheme="https", port=None)
            answer.headers["location"] = str(to)
        place = str(to)
        if foreign and follow_redirects and (fault := foreign_fault(place)):
            die(f"the site sent us on to {place}: {fault}", EXIT_UPSTREAM)
        if on_redirect:
            on_redirect(place)

    # An address that somebody else wrote goes through no proxy, so no certificate of one is taken for it.
    own = () if foreign else _own_lists()
    return httpx.Client(
        event_hooks={"response": [_note_list, redirected]},
        timeout=httpx.Timeout(timeout, connect=20.0),
        follow_redirects=follow_redirects,
        headers={"User-Agent": USER_AGENT},
        # A proxy would look up the names itself, unchecked, so an address of somebody else never goes through one.
        **({"transport": _transport(ssl_context(), True), "trust_env": False} if foreign else {"verify": ssl_context(own=own)}),
        # Some .gob.es servers omit FNMT's intermediate. httpx picks the mount per request, so after a redirect
        # the new host is verified with its own context.
        # shortcut: requests to these hosts ignore HTTPS_PROXY, pass proxy= to the transports if one is ever needed.
        mounts={
            "https://*.gob.es": _transport(ssl_context(fnmt=True, own=own), foreign),
            # The DOGC's file server has a valid certificate but offers only AES256-SHA, which Python leaves out by default.
            "https://portaldogc.gencat.cat": _transport(ssl_context(rsa_exchange=True, own=own), foreign),
        },
    )


_SENSITIVE_HEADERS = frozenset({"authorization", "cookie", "x-api-key", "uspto-api-key", "x-ibm-client-id", "x-xsrf-token"})


def _has_sensitive_headers(headers: dict[str, str] | None) -> bool:
    return bool(headers and any(k.lower() in _SENSITIVE_HEADERS for k in headers))


class _WithSecret(httpx.BaseTransport):
    """Adds parameters to the address, or an access token to the headers, when the request leaves, and nowhere else: the client goes on with
    what it was given, and so do its answers, its errors and its log."""

    def __init__(self, inner: httpx.BaseTransport, secret: dict[str, str], bearer: str = "") -> None:
        self._inner, self._secret, self._bearer = inner, secret, bearer

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url.copy_merge_params(self._secret) if self._secret else request.url
        sent = httpx.Request(request.method, url, headers=request.headers, stream=request.stream, extensions=request.extensions)
        if self._bearer:
            sent.headers["Authorization"] = f"Bearer {self._bearer}"
        return self._inner.handle_request(sent)

    def close(self) -> None:
        self._inner.close()


def _carry(client: httpx.Client, secret: dict[str, str], bearer: str = "") -> httpx.Client:
    """The client, sending these parameters and this token with each request, also through a proxy."""
    if not hasattr(client, "_transport") or not hasattr(client, "_mounts"):  # httpx has no public place for it
        raise RuntimeError("this version of httpx cannot keep a key out of its addresses")
    client._transport = _WithSecret(client._transport, secret, bearer)
    client._mounts = {where: transport and _WithSecret(transport, secret, bearer) for where, transport in client._mounts.items()}
    return client


class _NoCookieJar(http.cookiejar.CookieJar):
    """Stateless cookie jar that never stores or sends cookies across pooled public requests."""

    def extract_cookies(self, response: Any, request: Any) -> None:  # noqa: ARG002
        return None

    def add_cookie_header(self, request: Any) -> None:  # noqa: ARG002
        return None

    def set_cookie(self, cookie: Any) -> None:  # noqa: ARG002
        return None


_DEFAULT_MAKE_CLIENT = make_client
_POOL: httpx.Client | None = None
_POOL_LOCK = threading.Lock()


def _pool_client() -> httpx.Client:
    global _POOL
    with _POOL_LOCK:
        if _POOL is None or _POOL.is_closed:
            client = _DEFAULT_MAKE_CLIENT()
            client._cookies = httpx.Cookies(_NoCookieJar())
            _POOL = client
        return _POOL


def _close_pool() -> None:
    global _POOL
    with _POOL_LOCK:
        if _POOL is not None and not _POOL.is_closed:
            _POOL.close()
        _POOL = None


atexit.register(_close_pool)


class _RunState:
    """Per-command in-memory single-flight HTTP and derived-value cache (propagated to worker threads via with_ctx)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        # key -> (event, [(result, from_disk)] | [])
        self.http: dict[str, tuple[threading.Event, list[tuple[tuple[int, bytes, dict[str, str], str], bool]]]] = {}
        # key -> (event, owner_thread_id, [value] | [])
        self.memo: dict[Any, tuple[threading.Event, int, list[Any]]] = {}


@contextlib.contextmanager
def run_cache() -> Iterator[None]:
    """Scoped single-flight in-memory cache for one command run (cleared on exit; isolated per command)."""
    prev = _CTX.run_state
    state = prev or _RunState()
    _CTX.run_state = state
    try:
        yield
    finally:
        _CTX.run_state = prev
        if prev is None:
            with state.lock:
                state.http.clear()
                state.memo.clear()


def in_run() -> bool:
    """Whether `run_memo` keeps what it is given: inside a `run_cache()`."""
    return _CTX.run_state is not None


def run_memo(key: Any, builder: Callable[[], Any]) -> Any:
    """Memoize a read-only derived value (such as parsed XML) for the duration of an active `run_cache()`."""
    state = _CTX.run_state
    if state is None:
        return builder()
    tid = threading.get_ident()
    with state.lock:
        existing = state.memo.get(key)
        if existing is None:
            ev = threading.Event()
            slot: list[Any] = []
            state.memo[key] = (ev, tid, slot)
            owner = True
        else:
            ev, owner_tid, slot = existing
            if owner_tid == tid and not ev.is_set():
                # Re-entrant builder on the same thread: compute directly rather than self-deadlocking.
                return builder()
            owner = False
    if not owner:
        ev.wait()
        if slot:
            return slot[0]
        return builder()
    try:
        value = builder()
        slot.append(value)
        return value
    finally:
        if not slot:
            with state.lock:
                if state.memo.get(key) == (ev, tid, slot):
                    state.memo.pop(key, None)
        ev.set()


def _cache_key(
    url: str,
    params: Any,
    headers: dict[str, str] | None,
    *,
    method: str = "GET",
    json_body: Any = None,
    follow_redirects: bool = True,
) -> str:
    payload = json.dumps(
        {
            "method": method,
            "url": url,
            "params": params if isinstance(params, list) else sorted((params or {}).items()),
            "json_body": json_body,
            "headers": sorted((headers or {}).items()),
            **({} if follow_redirects else {"follow_redirects": False}),
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


_WHOLE_OR_PART = (200, 206)  # 206 comes only when `span` asked for a part


def _most(span: tuple[int | None, int]) -> int:
    return span[1] if span[0] is None else span[1] - span[0] + 1


def _part(client: httpx.Client, url: str, most: int, **how: Any) -> httpx.Response:
    """The answer to a request for some bytes of a file. The body is read only when it is that part: a server that sends the whole
    file instead is left before its body, and one that sends more than was asked for is cut off."""
    with client.stream("GET", url, **how) as r:
        body = bytearray()
        for piece in r.iter_raw() if r.status_code == 206 else ():
            body += piece
            if len(body) > most:
                break
        kept = [(k, v) for k, v in r.headers.raw if k.lower() not in (b"content-length", b"content-encoding", b"transfer-encoding")]  # raw: a file name can hold any letters
        return httpx.Response(r.status_code, headers=kept, content=bytes(body), request=r.request)


def _limited(client: httpx.Client, url: str, largest: int, tool: str, **how: Any) -> httpx.Response:
    """The answer, unless its body is larger than this: then the run ends, before the rest is read. A question in JSON is POSTed."""
    with client.stream("GET" if how.get("json") is None else "POST", url, **how) as r:
        body = bytearray()
        for piece in r.iter_bytes():
            body += piece
            if len(body) > largest:
                die(f"{r.url.host} sent more than {largest // 1_000_000} MB, so the download was stopped: ask for less", EXIT_UPSTREAM, tool=tool)
        kept = [(k, v) for k, v in r.headers.raw if k.lower() not in (b"content-length", b"content-encoding", b"transfer-encoding")]  # raw: a file name can hold any letters
        return httpx.Response(r.status_code, headers=kept, content=bytes(body), request=r.request)


def _wrong_part(span: tuple[int | None, int], r: httpx.Response) -> str | None:
    """Why the answer is not the part of the file that was asked for."""
    if r.status_code == 200:
        return "the whole file instead of the part asked for, so nothing was downloaded"
    told = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", r.headers.get("content-range", ""))
    if not told:
        return "a part without its place in the file"
    first, last, size = map(int, told.groups())
    wanted = (max(size - span[1], 0), size - 1) if span[0] is None else (span[0], min(span[1], size - 1))
    return None if (first, last) == wanted and len(r.content) == last - first + 1 else "another part of the file than was asked for"


def without(text: Any, hide: tuple[str, ...]) -> Any:
    """The text, or the bytes, without these secrets in any form a server repeats them: as they are, as in an address, in capitals."""
    for form in sorted({f for s in hide if s for f in (s, quote(s, safe=""), quote_plus(s))}, key=len, reverse=True):
        mark = "(your key)"
        text = re.sub(re.escape(form.encode()), mark.encode(), text, flags=re.I) if isinstance(text, bytes) else re.sub(re.escape(form), mark, text, flags=re.I)
    return text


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
    span: tuple[int | None, int] | None = None,
    largest: int | None = None,
    quota: tuple[int, float] | None = None,
    foreign: bool = False,
    secret: dict[str, str] | None = None,
    token: Callable[[], str] | None = None,
    tool: str = "tool",
) -> tuple[int, bytes, dict[str, str], str]:
    """HTTP GET with optional disk cache, shared per-host rate limit, and 429 backoff.

    The returned headers carry RETRIEVED_AT: when the body really came from the server, also on a cache hit.
    fixed marks a document that never changes under its address; it may come from the cache even in a recheck.
    on_redirect is told each address the site sends us on to, before it is opened, and may end the run.
    An HTTP 200 body that check gives a reason against ends the run (exit 4) and is never cached.
    body is POSTed as it is. It may hold a password, so its answer is never cached; use it only for read-only questions.
    span asks for some bytes of a large file: (first, last), or (None, n) for the last n. The answer has status 206 and is kept like
    a 200. A server that ignores the wish ends the run (exit 4) before it can send the whole file.
    largest ends the run (exit 4) when an answer to a GET or to a question in JSON has more bytes than this, without reading on.
    quota is (requests, seconds): how many the publisher allows in a time. Answers from the cache do not count.
    foreign marks an address that somebody else wrote, such as one in a catalogue: only https, and only hosts on the open internet,
    also after a redirect.
    secret holds parameters such as a key, for a publisher that takes it in the address only. They go to that address and stand in
    nothing else: no cache file, cache name, record, error or log. A redirect is not followed, and an answer that repeats one comes
    back with "(your key)" in its place and is not cached.
    token gives the access token of a publisher that wants one in the headers. It is asked for only when a request really leaves, and is
    kept out of everything in the same way. An answer is kept without it, so it must be one that every user of the publisher gets.
    """
    if secret or token:
        if not url.startswith("https://"):
            raise ValueError("a key is sent over https only")
        follow_redirects = False
    if foreign and (fault := foreign_fault(url)):
        die(f"{url!r} was not opened: {fault}", EXIT_UPSTREAM, tool=tool)
    if span:
        headers = {**(headers or {}), "Range": f"bytes=-{span[1]}" if span[0] is None else f"bytes={span[0]}-{span[1]}", "Accept-Encoding": "identity"}
    accept = next((v for k, v in (headers or {}).items() if k.lower() == "accept"), "")
    sensitive = body is not None or _has_sensitive_headers(headers)
    no_cache = bool(os.environ.get(NO_CACHE) or _CTX.call and _CTX.call.no_cache)
    if sensitive or (no_cache and not fixed) or on_redirect is not None:
        ttl_s = 0
    method = "GET" if json_body is None else "POST"
    req_key = _cache_key(url, params, headers, method=method, json_body=json_body, follow_redirects=follow_redirects) if not sensitive else ""

    run_state = _CTX.run_state
    run_owner = False
    run_ev: threading.Event | None = None
    run_slot: list[tuple[tuple[int, bytes, dict[str, str], str], bool]] | None = None
    require_live = ttl_s == 0
    # Separate forced-live keys from disk-eligible keys so a disk hit never satisfies a ttl_s=0 caller.
    run_key = f"{req_key}:{'live' if require_live else 'any'}" if (req_key and run_state is not None and on_redirect is None) else ""
    if run_key and run_state is not None:
        while True:
            with run_state.lock:
                # If a live fetch is already present or in flight, even ttl_s>0 callers can reuse it.
                live_entry = run_state.http.get(f"{req_key}:live")
                existing = live_entry if (not require_live and live_entry is not None) else run_state.http.get(run_key)
                if existing is None:
                    run_ev = threading.Event()
                    run_slot = []
                    run_state.http[run_key] = (run_ev, run_slot)
                    run_owner = True
                    break
                wait_ev, wait_slot = existing
            wait_ev.wait()
            if wait_slot:
                cached, from_disk = wait_slot[0]
                c_status, c_body, c_headers, c_url = cached
                disk_fresh = True
                if from_disk:
                    if require_live:
                        disk_fresh = False
                    else:
                        try:
                            age = time.time() - datetime.fromisoformat(c_headers[RETRIEVED_AT]).timestamp()
                            disk_fresh = 0 <= age <= ttl_s
                        except (KeyError, ValueError, TypeError):
                            disk_fresh = False
                if disk_fresh:
                    problem = _wrong_content(accept, c_body) or (check(c_body, c_headers) if check else None)
                    if problem:
                        die(f"{urlsplit(url).hostname or 'default'} answered HTTP 200 with {problem}: {c_url}", EXIT_UPSTREAM, tool=tool)
                    return cached
                # Cached disk hit is too old for our ttl_s; upgrade to the forced-live slot instead of spinning on :any.
                require_live = True
                run_key = f"{req_key}:live"
                continue
            # Owner failed or produced a non-200 response and evicted itself; loop to elect a single new owner.

    turn: Any = None
    try:
        entry: Path | None = None
        if ttl_s > 0 and req_key:
            # One file holds the metadata line and the body, so parallel writers cannot mix two answers.
            entry = cache_dir() / "http" / f"{req_key}.entry"
            entry.parent.mkdir(parents=True, exist_ok=True)
            hit = None if require_live else _read_cache(entry, ttl_s, accept, check)
            if not hit and not require_live:
                turn = _take_turn(req_key, urlsplit(url).hostname or "default", tool)
                hit = _read_cache(entry, ttl_s, accept, check)  # another process may have fetched it meanwhile
            if hit:
                if run_owner and run_slot is not None and hit[0] in _WHOLE_OR_PART:
                    run_slot.append((hit, True))
                return hit

        if _CTX.call and _CTX.call.offline:
            raise Stop(EXIT_UPSTREAM, f"not fetched yet: {without(url, tuple((secret or {}).values()))}")
        host = urlsplit(url).hostname or "default"
        last_err: str | None = None
        req_timeout = httpx.Timeout(timeout, connect=20.0)
        use_pool = make_client is _DEFAULT_MAKE_CLIENT and on_redirect is None and not sensitive and not foreign and not secret and not token
        bearer = token() if token else ""
        hidden = (*(secret or {}).values(), *([bearer] if bearer else []))
        for attempt in range(retries + 1):
            # Allow the normal queue, but do not sit out another process's 429 pause with --no-wait.
            if not rate_limit(host, min_interval_s, max_wait_s=30.0 if no_wait_429 else None, tool=tool):
                die(f"{host} is in a rate-limit pause started by another process", EXIT_UPSTREAM, tool=tool)
            if quota:
                _take_quota(host, *quota, tool)
            try:
                if use_pool:
                    client = _pool_client()
                    if span:
                        r = _part(client, url, _most(span), params=params, headers=headers, timeout=req_timeout, follow_redirects=follow_redirects)
                    elif largest:
                        r = _limited(client, url, largest, tool, params=params, headers=headers, json=json_body, timeout=req_timeout, follow_redirects=follow_redirects)
                    elif json_body is None:
                        r = client.get(url, params=params, headers=headers, timeout=req_timeout, follow_redirects=follow_redirects)
                    else:
                        r = client.post(url, params=params, headers=headers, json=json_body, timeout=req_timeout, follow_redirects=follow_redirects)
                else:
                    with make_client(timeout=timeout, follow_redirects=follow_redirects, on_redirect=on_redirect, **({"foreign": True} if foreign else {})) as client:
                        if secret or bearer:
                            _carry(client, secret or {}, bearer)
                        if span:
                            r = _part(client, url, _most(span), params=params, headers=headers)
                        elif largest:
                            r = _limited(client, url, largest, tool, params=params, headers=headers, json=json_body)
                        elif body is not None:
                            r = client.post(url, params=params, headers=headers, content=body)
                        elif json_body is None:
                            r = client.get(url, params=params, headers=headers)
                        else:
                            r = client.post(url, params=params, headers=headers, json=json_body)
            except httpx.HTTPError as exc:
                if fault := certificate_fault(exc, host):  # the same check gives the same answer: asked once
                    die(fault, EXIT_UPSTREAM, tool=tool)
                last_err = without(f"{type(exc).__name__}: {exc}", hidden)
                if attempt < retries:
                    time.sleep(min(10.0, 2.0 ** (attempt + 1)))
                    continue
                die(f"HTTP request failed for {url}: {last_err}", EXIT_UPSTREAM, tool=tool)

            if r.status_code == 429:
                retry_after = r.headers.get("retry-after")
                wait = max(_retry_after_s(retry_after), backoff_429_s)
                back_off(host, wait, closed=wait > MAX_PAUSE_S)  # rate_limit waits for it before the retry
                if no_wait_429 or attempt >= retries or wait > MAX_PAUSE_S:
                    die(f"HTTP 429 rate-limited by {host} (back off >= {int(wait)}s)", EXIT_UPSTREAM, tool=tool)
                info(f"HTTP 429 from {host}; backing off {int(wait)}s", tool=tool)
                continue

            if r.status_code in (502, 503, 504, 520, 521, 522, 523, 524):  # 520 to 524: Cloudflare did not reach the site behind it
                # What is said about robots.txt alone does not close the site: the document request decides.
                asked = 0.0 if urlsplit(url).path == "/robots.txt" else _retry_after_s(r.headers.get("retry-after"))
                if asked:
                    back_off(host, asked, closed=asked > SHORT_WAIT_S)
                if asked > SHORT_WAIT_S:
                    info(f"HTTP {r.status_code} from {host}, which asks programs to wait {int(asked)}s; not asking again", tool=tool)
                elif attempt < retries:
                    time.sleep(min(15.0, 2.0 ** (attempt + 1)))
                    continue

            resp_headers = {k.lower(): without(v, hidden) for k, v in r.headers.items()}
            final_url = without(str(r.url), hidden)
            content = without(r.content, hidden)
            retrieved_at = now_iso()
            problem = None
            if span and r.status_code in _WHOLE_OR_PART:
                problem = _wrong_part(span, r)
            if not problem and r.status_code in _WHOLE_OR_PART:
                problem = _wrong_content(accept, content) or (check(content, resp_headers) if check else None)
            if problem:
                die(f"{host} answered HTTP {r.status_code} with {problem}: {final_url}", EXIT_UPSTREAM, tool=tool)
            result = (r.status_code, content, {**resp_headers, RETRIEVED_AT: retrieved_at}, final_url)
            if entry is not None and content == r.content and r.status_code in _WHOLE_OR_PART and content.strip():
                meta = {
                    "status": r.status_code,
                    "headers": resp_headers,
                    "final_url": final_url,
                    "retrieved_at": retrieved_at,
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
                tmp = entry.with_name(f".{entry.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp")
                try:
                    tmp.write_bytes(json.dumps(meta).encode("utf-8") + b"\n" + content)
                    _replace_cache(tmp, entry)
                finally:
                    tmp.unlink(missing_ok=True)
            if run_owner and run_slot is not None and r.status_code in _WHOLE_OR_PART and content.strip():
                run_slot.append((result, False))
            return result

        die(f"Exhausted retries for {url}: {last_err}", EXIT_UPSTREAM, tool=tool)
        raise AssertionError("unreachable")
    finally:
        if turn is not None:
            _end_turn(turn)
        if run_owner and run_state is not None and run_ev is not None and run_slot is not None:
            if not run_slot:
                with run_state.lock:
                    if run_state.http.get(run_key) == (run_ev, run_slot):
                        run_state.http.pop(run_key, None)
            run_ev.set()


def cached_post_json(url: str, payload: Any, **how: Any) -> tuple[int, bytes, dict[str, str], str]:
    """A read-only question sent as a JSON POST, with the cache, rate limit and retries of cached_get. Never for a request that changes something."""
    if payload is None:
        die("cached_post_json requires a JSON payload", EXIT_USAGE, tool=how.get("tool", "tool"))
    return cached_get(url, json_body=payload, **how)


@contextlib.contextmanager
def manifest_lock(folder: Path) -> Iterator[None]:
    """Hold a folder's manifest while its files are written or read together with it."""
    try:
        # Fazan's sources folder ignores its contents in Git. Windows cannot open a directory this way.
        fh = (os.open(folder / MANIFEST_LOCK, os.O_RDWR | os.O_CREAT | os.O_BINARY)
              if os.name == "nt" else os.open(folder, os.O_RDONLY))
    except OSError as exc:  # going on without the lock could pair a file with another file's record
        die(f"cannot lock {folder}: {exc.strerror}. The folder must be readable", EXIT_UPSTREAM)
    try:
        lock(fh)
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
# What a law file has to say about itself: whose law, whether from the official source (None: not known), whether in force.
LAW_FACTS = ("jurisdiction", "official", "act_status")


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
    """Atomically write an artifact file and emit its record as one line of JSON, which a typed command shortens to its receipt.

    Pass source_bytes when content is derived from a download, so the record also hashes the original.
    """
    if kind not in KINDS or "kind" in (extra or {}):
        raise ValueError(f"unknown kind of file: {kind!r}")
    if kind in ("law", "comparison", "corrigendum") and (missing := [fact for fact in LAW_FACTS if fact not in (extra or {})]):
        raise ValueError(f"the record of {filename} does not say: {', '.join(missing)}")
    if not retrieved_at:
        raise ValueError(f"the record of {filename} does not say when the source was read")
    if filename.casefold() == MANIFEST_LOCK:
        raise ValueError(f"{filename} is an internal lock file")
    dest_dir = Path(out_dir)
    if dest_dir.suffix in (".md", ".json", ".pdf", ".txt", ".html") and not dest_dir.is_dir():
        die(f"--out is a folder, and {str(out_dir)!r} looks like a file: leave it out to save in ./sources under Fazan's own file name", EXIT_USAGE)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / filename
    raw = content.encode("utf-8") if isinstance(content, str) else content
    tmp = dest.with_name(f".{dest.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp")

    # Store relative path when writing under a `sources/` directory so absolute local paths do not leak into manifest.jsonl.
    stored_path = f"sources/{filename}" if dest_dir.name == "sources" else dest.as_posix()
    record: dict[str, Any] = {
        "path": stored_path,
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
    if _OWN_LIST_USED:
        record["certificate_list"] = f"{', '.join(sorted(_OWN_LIST_USED))}: a connection of this download had a certificate that is not on the public list, such as that of a sandbox or a company's proxy"
    # The command lets `fazan evidence recheck` ask the same question again. asked_at is not retrieved_at when the text came
    # from the cache: a question about "today" is recognised by the day it was asked.
    command = _CTX.call.command if _CTX.call else [Path(sys.argv[0]).stem, *(word for word in sys.argv[1:] if word != "--json")]
    # Escape U+2028/U+2029 (ensure_ascii=False leaves them raw) so JSONL lines cannot split on Unicode line separators.
    line = json.dumps({"file": filename, "asked_at": now_iso(), "command": command, **record}, ensure_ascii=False).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    # File and record change under one lock, so the newest record always describes the file that is there.
    with manifest_lock(dest_dir), (dest_dir / MANIFEST).open("a", encoding="utf-8") as fh:
        tmp.write_bytes(raw)
        os.replace(tmp, dest)
        fh.write(line + "\n")
    out_record = {**record, "path": dest.as_posix()}
    emit(receipt.short(out_record) if fazan.short_receipts and not _CTX.call else out_record)
    return out_record
