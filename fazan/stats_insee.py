"""French statistics (INSEE, Banque de données macro-économiques) for `fazan stats`: time series such as the index for rents.

The service answers without a key, in SDMX-ML only: https://www.insee.fr/en/information/2868055 (read 27 December 2026).
"""
from __future__ import annotations

import argparse
import re
from typing import Any

from lxml import etree

from fazan._http import EXIT_NOT_FOUND, EXIT_USAGE
from fazan._stats import Answer, Row, add_out, add_period, add_search, check, code_of, fetch, in_order, limit_arg, matches, save, show, stop, to_csv, words

BASE = "https://api.insee.fr/series/BDM/V1/"
CREDIT = "Source: Insee, Licence Ouverte 2.0; give the day of the last update. https://www.insee.fr/en/information/2409130"
FREQ = {"A": "year", "S": "half-year", "T": "quarter", "B": "two months", "M": "month"}


def _xml(got: Answer) -> Any:
    try:
        return etree.fromstring(got.body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
    except etree.XMLSyntaxError as exc:
        stop(f"INSEE sent something that is no XML: {exc}")


def _ask(path: str, params: dict[str, str], ttl_s: int, nothing: str, too_much: str = "") -> tuple[Any, Answer]:
    got = fetch(BASE + path, "INSEE", params=params, accept="application/xml", ttl_s=ttl_s, pause=2.0, no_wait_429=True, may_fail=(404, 413))
    if got.status == 404:
        stop(nothing, EXIT_NOT_FOUND)
    if got.status == 413:
        stop(too_much or "INSEE says that the answer is too large: ask for fewer series or years", EXIT_USAGE)
    return _xml(got), got


def _sets() -> list[Row]:
    root, _ = _ask("dataflow/FR1/all", {}, 86400, "INSEE sent no list of datasets")
    out = []
    for f in root.iter("{*}Dataflow"):
        names = {n.get("{http://www.w3.org/XML/1998/namespace}lang"): (n.text or "").strip() for n in f.findall("{*}Name")}
        notes = " ".join(t.strip() for t in f.xpath(".//*[local-name()='AnnotationText']/text()"))
        count = re.search(r"Nombre de séries\s*:\s*([\d\s]+)", notes)
        out.append({"dataset": f.get("id"), "title": names.get("fr"), "title_en": names.get("en"), "series": int(re.sub(r"\D", "", count[1])) if count else None,
                    "page": next(iter(f.xpath(".//*[local-name()='AnnotationURL']/text()")), None)})
    if not out:
        stop("INSEE sent an empty list of datasets")
    return out


def cmd_search(a: argparse.Namespace) -> None:
    query, sets = " ".join(a.query), _sets()
    show([s for s in sets if matches(query, s["dataset"], s["title"] or "", s["title_en"] or "")], a.limit, f"{query!r} among the {len(sets)} datasets of INSEE")


def cmd_series(a: argparse.Namespace) -> None:
    sets = {s["dataset"]: s for s in _sets()}
    about = sets.get(code_of(a.dataset, sets, "the datasets of INSEE") or "")
    if about is None:
        stop(f"INSEE has no dataset {a.dataset}: `fazan stats insee search` finds one", EXIT_NOT_FOUND)
    root, _ = _ask(f"data/{about['dataset']}", {"detail": "nodata"}, 86400, f"INSEE lists no series in {about['dataset']}",
                   f"INSEE does not list the {about['series'] or 'many'} series of {about['dataset']} in one answer. Find the number of the series (idbank) on {about['page']}")
    query = " ".join(a.grep or [])
    show([{"series": s.get("IDBANK"), "title": s.get("TITLE_FR"), "title_en": s.get("TITLE_EN"), "by": FREQ.get(s.get("FREQ"), s.get("FREQ")), "last_update": s.get("LAST_UPDATE"),
           "stopped": _stopped(s)}
          for s in sorted(root.iter("{*}Series"), key=_stopped) if matches(query, s.get("IDBANK") or "", s.get("TITLE_FR") or "", s.get("TITLE_EN") or "")],
         a.limit, f"{query!r} among the series of {about['dataset']}")


def _stopped(s: Any) -> bool:
    """Whether INSEE has stopped a series. Not every answer has the mark, but the title says it too."""
    return s.get("SERIE_ARRETEE") == "TRUE" or "arrêtée" in (s.get("TITLE_FR") or "").lower()


def _period(text: str, freq: str) -> str:
    if freq == "B":
        stop(f"INSEE sent figures for two months each ({text}), which Fazan cannot check")
    return text


def cmd_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    ids = words(a.series, "the list of series")
    if bad := [i for i in ids if not re.fullmatch(r"\d{9}", i)]:
        stop(f"{', '.join(bad)} is no series of INSEE: write the nine digits of its idbank, such as 001515333", EXIT_USAGE)
    root, got = _ask(f"data/SERIES_BDM/{'+'.join(ids)}", {k: v for k, v in (("startPeriod", a.since), ("endPeriod", a.until)) if v}, 3600,
                     f"INSEE has no figure for {', '.join(ids)} from {a.since or 'the start'} to {a.until or 'the latest'}")
    rows, titles, updated, stopped = [], [], [], []
    for s in root.iter("{*}Series"):
        titles.append(s.get("TITLE_FR") or "")
        updated.append(s.get("LAST_UPDATE") or "")
        if _stopped(s):
            stopped.append(s.get("IDBANK"))
        for o in s.iter("{*}Obs"):
            rows.append({"series": s.get("IDBANK"), "title": s.get("TITLE_FR"), "frequency": FREQ.get(s.get("FREQ"), s.get("FREQ")), "period": _period(o.get("TIME_PERIOD") or "", s.get("FREQ") or ""),
                         "value": o.get("OBS_VALUE") or "", "status": o.get("OBS_STATUS"), "quality": o.get("OBS_QUAL"), "printed_in_journal_officiel": o.get("DATE_JO"),
                         "unit": s.get("UNIT_MEASURE"), "unit_mult": s.get("UNIT_MULT")})
    rows.sort(key=lambda r: (ids.index(r["series"]) if r["series"] in ids else -1, r["period"]))
    facts = check(rows, "INSEE", series=["series"], wanted={"series": ids}, period="period", value="value", since=a.since, until=a.until)
    if early := [r for r in rows if r["quality"] == "P"]:
        facts["notes"].append(f"{len(early)} figures are provisional, the first of {early[0]['period']}")
    if stopped:
        facts["notes"].append(f"INSEE no longer continues {', '.join(stopped)}: look for the series that took its place")
    facts["complete"] = not facts["notes"]
    save(a, f"insee_{'_'.join(ids)}_{a.since or ''}_{a.until or ''}", to_csv(rows), [got], facts, dataset=f"insee:{','.join(ids)}", title="; ".join(titles), last_update=max(updated),
         page=f"https://www.insee.fr/fr/statistiques/serie/{ids[0]}", credit=CREDIT)


def add_parsers(top: Any) -> None:
    sub = top.add_parser("insee", help="French statistics (INSEE): time series such as the rent index (IRL)").add_subparsers(dest="cmd", required=True)
    add_search(sub, "search", "Find a dataset by the words of its title, French or English (list kept for a day)").set_defaults(fn=cmd_search)
    p = sub.add_parser("series", help="The series of a dataset, with their numbers")
    p.add_argument("dataset", help="Dataset as `search` prints it, e.g. IRL")
    p.add_argument("grep", nargs="*", help="Only series with these words")
    p.add_argument("--limit", type=limit_arg, default=25)
    p.set_defaults(fn=cmd_series)
    p = sub.add_parser("data", help="One or more series as CSV")
    p.add_argument("series", help="Nine digits (idbank) or a comma list. 001515333: rent reference index (IRL)")
    add_period(p)
    add_out(p)
    p.set_defaults(fn=cmd_data)
