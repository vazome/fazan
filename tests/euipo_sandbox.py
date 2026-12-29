"""Try the EUIPO and TMview commands against EUIPO's sandbox, which holds test data and not the register.

    EUIPO_CLIENT_ID=... EUIPO_CLIENT_SECRET=... python -m tests.euipo_sandbox search adidas --office tmview --origin ES

The product has no switch for this, so test data cannot be taken for the register. Everything here says SANDBOX, and files go to a folder that is deleted.
It is no part of the tests: those need no network.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from fazan import law, trademark

SANDBOX = {
    "EU_TOKEN": "https://auth-sandbox.euipo.europa.eu/oidc/accessToken",
    "EU_API": "https://api-sandbox.euipo.europa.eu/trademark-search/trademarks",
    "TMVIEW_API": "https://api-sandbox.euipo.europa.eu/tmview-search/trademarks",
}
WARNING = "SANDBOX, TEST DATA, NOT THE REGISTER"


def main(argv: list[str]) -> None:
    if not {"eu", "tmview"} & set(argv):
        sys.exit("only --office eu and --office tmview have a sandbox")
    for name, address in SANDBOX.items():
        setattr(trademark, name, address)
    for office in ("eu", "tmview"):
        trademark.OFFICES[office] = trademark.OFFICES[office]._replace(register=f"{WARNING}: {trademark.OFFICES[office].register}")
    mark = trademark._mark
    trademark._mark = lambda office, **known: mark(office, **{**known, "register": f"{WARNING}: {known.get('register', office)}"})
    with tempfile.TemporaryDirectory(prefix="fazan-sandbox-") as folder:
        print("SANDBOX: test data, not the register", file=sys.stderr)
        sys.argv = ["fazan law", "trademark", *argv, *(["--out", folder] if argv[0] == "text" else [])]
        try:
            law.main()
        finally:
            for file in sorted(Path(folder).glob("*.md")):
                print("SANDBOX TEXT:", file.read_text(encoding="utf-8")[:3000])


if __name__ == "__main__":
    main(sys.argv[1:])
