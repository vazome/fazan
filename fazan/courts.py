"""Decisions of supreme courts of countries whose law Fazan compares, each from the court itself: `fazan law courts search|text se ...`.

This is the list of the courts. Each stands in a module of its own, with the way to read its site and its row; the commands and the way a
decision proves itself are those of `const_courts`. What these modules add: whose words a reader looks at. A decision can print those of the
courts below, of the parties or of single judges. Headings added by Fazan set them apart, and `doubts.of_speaker` reads them.
"""
from __future__ import annotations

from typing import Any

from fazan import be_courts, cz_courts, ee_courts, hk_courts, ie_courts, jp_courts, se_courts, us_bia, us_ny_courts, us_state_courts, wipo_panels
from fazan.const_courts import Court, register

COURTS: dict[str, Court] = {
    **se_courts.COURTS,
    **hk_courts.COURTS,
    **ee_courts.COURTS,
    **cz_courts.COURTS,
    **us_bia.COURTS,
    **be_courts.COURTS,
    **wipo_panels.COURTS,
    **us_ny_courts.COURTS,
    **us_state_courts.COURTS,
    **ie_courts.COURTS,
    **jp_courts.COURTS,
}


def add_parser(top: Any) -> None:
    register(top, "courts", "", COURTS, "Decisions of courts and tribunals")
