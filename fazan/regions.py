"""Parts of a country with laws of their own, other than the US states: a canton, a province, a Land, an Australian state. One row
for each. It imports nothing of Fazan, since `act` knows the numbers of laws by it.

One module reads all the regions of a country that it knows: `fazan law au-qld search|text|applicable`. A new region of a kind the
module knows needs a row here and what the module says; a new country needs the module too. `tests/test_countries.py` says what else."""
from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Region:
    """It has the fields of `act.Country` too, so that both can stand in `act.PLACES`."""

    code: str  # au-qld: the code of the country, a dash, and a short name of the region
    name: str  # as people write it, and no other place in `act.PLACES` has
    module: str  # of Fazan, for all regions of the country that are read the same way: "au_states"
    form: str  # of the number of a law behind "au-qld/", as a regular expression without groups that have a name
    example: str  # the number of a law, as `fazan compare` takes it
    article: str  # and one of its provisions, as people write it
    hosts: tuple[str, ...]  # where its official texts come from, each with a dot before it
    credit: str  # what the publisher asks for in a copy: docs/source-terms.md
    language: str  # of the titles that `fazan search --in` looks through
    addresses: tuple[str, ...] = ()  # of a law on the official site: regular expressions with (?P<id>), and (?P<provision>) where it names one
    capitals: bool | None = None  # True: letters in a number are capitals; False: small; None: kept as they were written


# Kept by country, so that two people who add regions do not write in the same place.
AUSTRALIA: tuple[Region, ...] = ()
CANADA: tuple[Region, ...] = ()
SWITZERLAND: tuple[Region, ...] = ()
AUSTRIA: tuple[Region, ...] = ()
GERMANY: tuple[Region, ...] = ()

REGIONS = {r.code: r for r in (*AUSTRALIA, *CANADA, *SWITZERLAND, *AUSTRIA, *GERMANY)}


def named(text: str) -> tuple[str, str, str] | None:
    """(code, number with the code before it, provision) of a law of a region, by its number or its address. None: no form known here."""
    text = text.strip()
    for r in REGIONS.values():
        for form in (rf"{r.code}/(?P<id>{r.form})(?P<provision>#[^\s#]+)?", *r.addresses):
            if found := re.fullmatch(form, text, re.I):
                number = found["id"] if r.capitals is None else found["id"].upper() if r.capitals else found["id"].lower()
                return r.code, f"{r.code}/{number}", found.groupdict().get("provision") or ""
    return None
