import ssl
import unittest
from unittest import mock

import httpx

from fazan._http import make_client, ssl_context


def _trusts_fnmt_intermediate(ctx: ssl.SSLContext) -> bool:
    subjects = [dict(x[0] for x in c["subject"]) for c in ctx.get_ca_certs()]
    return "AC Componentes Informáticos" in [s.get("organizationalUnitName") for s in subjects]


class SslContextTest(unittest.TestCase):
    def test_checks_stay_on_and_only_the_fnmt_context_has_the_intermediate(self):
        for fnmt in (False, True):
            ctx = ssl_context(fnmt=fnmt)
            self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
            self.assertTrue(ctx.check_hostname)
            self.assertEqual(_trusts_fnmt_intermediate(ctx), fnmt)

    def test_the_dogc_file_server_gets_one_more_cipher_and_nothing_less(self):
        def ciphers(ctx):
            return {c["name"] for c in ctx.get_ciphers()}

        plain, seen = ssl_context(), {}

        def answer(transport, request):
            seen[request.url.host] = transport._pool._ssl_context
            return httpx.Response(200)

        hosts = ["portaldogc.gencat.cat", "portaljuridic.gencat.cat", "portaldogc.gencat.cat.example.org", "x.portaldogc.gencat.cat"]
        with mock.patch.object(httpx.HTTPTransport, "handle_request", autospec=True, side_effect=answer), make_client() as client:
            for host in hosts:
                client.get(f"https://{host}/")
        expected_extra = {"AES256-SHA"} - ciphers(plain)
        for host, ctx in seen.items():
            self.assertEqual((ctx.verify_mode, ctx.check_hostname, ctx.security_level), (ssl.CERT_REQUIRED, True, plain.security_level), host)
            self.assertEqual(ctx.minimum_version, plain.minimum_version)
            if host == hosts[0]:
                self.assertIn("AES256-SHA", ciphers(ctx), host)
            self.assertEqual(ciphers(ctx) - ciphers(plain), expected_extra if host == hosts[0] else set(), host)
            self.assertLessEqual(ciphers(plain), ciphers(ctx))

    def test_each_host_of_a_redirect_chain_gets_its_own_trust(self):
        chain = ["www.interior.gob.es", "example.org", "evilgob.es", "sede.gob.es.example.org", "a.b.gob.es", "www.boe.es"]
        seen = {}

        def answer(transport, request):
            ctx = transport._pool._ssl_context
            self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
            seen[request.url.host] = _trusts_fnmt_intermediate(ctx)
            rest = chain[chain.index(request.url.host) + 1 :]
            return httpx.Response(302, headers={"location": f"https://{rest[0]}/"}) if rest else httpx.Response(200)

        with mock.patch.object(httpx.HTTPTransport, "handle_request", autospec=True, side_effect=answer), make_client() as client:
            client.get(f"https://{chain[0]}/")
        self.assertEqual(seen, {h: h in ("www.interior.gob.es", "a.b.gob.es") for h in chain})


if __name__ == "__main__":
    unittest.main()
