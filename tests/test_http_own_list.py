"""A certificate list of the user's environment: for the sandbox or the company whose proxy opens each connection. The checks stay on."""
from __future__ import annotations

import contextlib
from datetime import datetime, timedelta, timezone
import http.server
import io
import json
import os
from pathlib import Path
import ssl
import tempfile
import threading
import unittest
from unittest import mock

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
import httpx

from fazan import _http


def _certificate(name: str, by: tuple | None = None) -> tuple:
    """(certificate, key) of an authority, or of a site signed by one."""
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    issuer, signer = (by[0].subject, by[1]) if by else (subject, key)
    now = datetime.now(timezone.utc)
    made = x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(key.public_key()).serial_number(x509.random_serial_number())
    made = made.not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1)).add_extension(x509.BasicConstraints(ca=not by, path_length=None), critical=True)
    made = made.add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
    made = made.add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(signer.public_key()), critical=False)
    made = made.add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False) if by else made.add_extension(
        x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
    return made.sign(signer, hashes.SHA256()), key


def _pem(certificate: x509.Certificate) -> bytes:
    return certificate.public_bytes(serialization.Encoding.PEM)


class OwnList(unittest.TestCase):
    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.dir = Path(held.name)
        self.authority, other = _certificate("Sandbox proxy"), _certificate("Somebody else")
        site, key = _certificate("localhost", self.authority)
        (self.dir / "proxy.pem").write_bytes(_pem(self.authority[0]))
        (self.dir / "other.pem").write_bytes(_pem(other[0]))
        (self.dir / "site.pem").write_bytes(_pem(site) + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        self.tries = tries = []

        class Site(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.send_header("Content-Length", "13")
                self.send_header(_http.OWN_LIST, "a site cannot say this of itself")
                self.end_headers()
                self.wfile.write(b"words of a law")

            def log_message(self, *args: object) -> None:
                pass

        class Server(http.server.ThreadingHTTPServer):
            def finish_request(self, request: object, address: object) -> None:
                tries.append(address)
                with contextlib.suppress(OSError):
                    super().finish_request(tls.wrap_socket(request, server_side=True), address)

        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(self.dir / "site.pem")
        server = Server(("127.0.0.1", 0), Site)
        self.url = f"https://localhost:{server.server_port}/law"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    @contextlib.contextmanager
    def run_with(self, **variables: str):
        """A new run of the program with these variables."""
        def forget() -> None:
            _http._close_pool()
            _http._own_lists.cache_clear()
            _http._OWN_LIST_USED.clear()

        clean = {k: v for k, v in os.environ.items() if k not in ("SSL_CERT_FILE", "SSL_CERT_DIR") and not k.lower().endswith("_proxy")}
        self.err = io.StringIO()
        with mock.patch.dict(os.environ, {**clean, "XDG_CACHE_HOME": str(self.dir), **variables}, clear=True), contextlib.redirect_stderr(self.err):
            forget()
            try:
                yield
            finally:
                forget()

    def get(self, **how: object) -> tuple:
        return _http.cached_get(self.url, tool="law", **how)

    def record(self) -> dict:
        with contextlib.redirect_stdout(io.StringIO()):
            _http.write_artifact(self.dir / "sources", "x.md", "words", kind="page", source_url=self.url, retrieved_at="2026-12-29T00:00:00Z")
        return json.loads((self.dir / "sources/manifest.jsonl").read_text().splitlines()[-1])

    def test_an_unknown_certificate_is_refused_once_with_what_to_do(self) -> None:
        with self.run_with(), self.assertRaises(SystemExit) as stop:
            self.get()
        self.assertEqual((stop.exception.code, len(self.tries)), (_http.EXIT_UPSTREAM, 1), "asked again although the answer cannot change")
        for told in ("was not accepted", "outside the sandbox", "SSL_CERT_FILE", "do not trust this connection", "cannot be switched off"):
            self.assertIn(told, self.err.getvalue())

    def test_the_list_of_the_environment_is_trusted_and_told(self) -> None:
        with self.run_with(SSL_CERT_FILE=str(self.dir / "proxy.pem")):
            _, body, headers, _ = self.get(ttl_s=900)
            self.assertEqual((body, headers[_http.OWN_LIST]), (b"words of a la", "SSL_CERT_FILE"))
            self.assertIn("not on the public list", self.record()["certificate_list"])
        with self.run_with(SSL_CERT_FILE=str(self.dir / "proxy.pem")):  # from the cache: the record tells it all the same
            self.get(ttl_s=900)
            self.assertEqual(len(self.tries), 1)
            self.assertIn("SSL_CERT_FILE", self.record()["certificate_list"])
        with self.run_with(), self.assertRaises(SystemExit):  # who trusts the public list alone does not get that copy
            self.get(ttl_s=900)

    def test_a_certificate_of_the_public_list_is_not_told(self) -> None:
        public = frozenset({self.authority[0].public_bytes(serialization.Encoding.DER)})
        with self.run_with(SSL_CERT_FILE=str(self.dir / "proxy.pem")), mock.patch.object(_http, "_public_list", return_value=public):
            self.assertNotIn(_http.OWN_LIST, self.get()[2])
            self.assertNotIn("certificate_list", self.record())

    def test_another_list_or_a_broken_one_opens_nothing(self) -> None:
        (self.dir / "broken.pem").write_text("no certificate")
        for file in ("other.pem", "broken.pem", "missing.pem"):
            with self.subTest(file), self.run_with(SSL_CERT_FILE=str(self.dir / file)), self.assertRaises(SystemExit):
                self.get()
            self.assertEqual("cannot be read, and is left out" in self.err.getvalue(), file != "other.pem")
        with self.run_with(SSL_CERT_DIR=str(self.dir / "nowhere")):
            self.assertEqual(_http._own_lists(), ())

    def test_every_check_stays_on(self) -> None:
        with self.run_with(SSL_CERT_FILE=str(self.dir / "proxy.pem")):
            ctx, plain = _http.ssl_context(own=_http._own_lists()), _http.ssl_context()
            self.assertEqual((ctx.verify_mode, ctx.check_hostname, ctx.security_level, ctx.minimum_version), (ssl.CERT_REQUIRED, True, plain.security_level, plain.minimum_version))
            self.assertEqual(set(ctx.get_ca_certs(True)) - set(plain.get_ca_certs(True)), {self.authority[0].public_bytes(serialization.Encoding.DER)})
            with self.assertRaises(httpx.ConnectError), _http.make_client() as client:  # signed by the proxy, but for another name
                client.get(self.url.replace("localhost", "127.0.0.1"))
            with _http.make_client(foreign=True) as client:  # an address that somebody else wrote goes through no proxy
                self.assertEqual(client._transport._pool._ssl_context.get_ca_certs(True), plain.get_ca_certs(True))


if __name__ == "__main__":
    unittest.main()
