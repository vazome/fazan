"""Tests need no network. This file closes it for all of them: every test file is loaded before the first test runs."""

from __future__ import annotations

import socket
import unittest
from typing import Any
from urllib.request import urlopen

_HERE = ("127.0.0.1", "::1", "localhost")
_connect, _look_up = socket.socket.connect, socket.getaddrinfo


class Closed(OSError):
    """A test asked for a site."""


def _only_here(self: socket.socket, address: Any) -> None:
    if isinstance(address, tuple) and address[0] not in _HERE:
        raise Closed(f"tests have no network, and this one asked for {address[0]}")
    _connect(self, address)


def _names_here(host: Any, *more: Any, **how: Any) -> Any:
    if host not in (*_HERE, None):
        raise Closed(f"tests have no network, and this one asked for {host}")
    return _look_up(host, *more, **how)


socket.socket.connect, socket.getaddrinfo = _only_here, _names_here  # type: ignore[method-assign, assignment]


class Network(unittest.TestCase):
    def test_it_is_closed(self) -> None:
        """Three tests of `fazan compare` asked the BOE in truth. On 2 January 2027 it was slow, and the run ended in the middle."""
        with self.assertRaisesRegex(OSError, "tests have no network"):
            urlopen("https://www.boe.es/", timeout=5)


if __name__ == "__main__":
    unittest.main()
