"""Japan's Statistics Dashboard for `fazan stats estat`: main figures of its offices for the country, prefectures and cities."""
from __future__ import annotations

import argparse
import re
from typing import Any

from fazan._http import EXIT_NOT_FOUND, EXIT_USAGE, info, parse_json
from fazan._stats import TOOL, Answer, Row, add_out, add_period, add_search, check, days, fetch, in_order, limit_arg, matches, save, show, stop, to_csv, within, words
from fazan.stats_cube import Dim, find_codes

API = "https://dashboard.e-stat.go.jp/api/1.0/Json/"  # no account is asked: https://dashboard.e-stat.go.jp/en/static/api
WHO = "Statistics Dashboard of Japan"
PAGE = "https://dashboard.e-stat.go.jp/en/"
CREDIT = ("Source: Statistics Dashboard (https://dashboard.e-stat.go.jp/en/), Public Data License 1.0: say what you changed. This service uses the API feature of Statistics Dashboard, "
          "but the contents of this service are not guaranteed by the Statistics Bureau of Japan. https://dashboard.e-stat.go.jp/en/static/terms")
CYCLES = {"1": "month", "2": "quarter", "3": "year", "4": "fiscal year, April to March"}
LEVELS = {"1": "countries", "2": "Japan", "3": "prefectures", "4": "cities"}
SEASONAL = {"1": "original", "2": "seasonally adjusted"}
JAPAN = "00000"


def _ask(method: str, root: str, params: dict[str, str], ttl_s: int) -> tuple[dict[str, Any] | None, Answer]:
    """The answer below its status, or None when the service says that it has nothing. It says so with HTTP 200."""
    got = fetch(API + method, WHO, params={"Lang": "EN", **params}, ttl_s=ttl_s, may_fail=(400,))
    j = parse_json(got.body, WHO, tool=TOOL)
    body = j.get(root) if isinstance(j, dict) else None
    result = body.get("RESULT") if isinstance(body, dict) else None
    if not isinstance(result, dict) or got.status != 200 or str(result.get("status")) not in ("0", "1"):
        stop(f"{WHO} refused the question: {result.get('errorMsg') if isinstance(result, dict) else str(j)[:200]}")
    return (body if str(result["status"]) == "0" else None), got


def _several(x: Any) -> list[Any]:
    return x if isinstance(x, list) else [] if x is None else [x]


def period_of(code: str) -> str | None:
    """20261100, 20263Q00, 2026CY00 and 2026FY00 in the form that periods are read in. A fiscal year goes by the year in which it begins."""
    for pattern, form in ((r"(\d{4})(\d\d)00", "{}-{}"), (r"(\d{4})([1-4])Q00", "{}-Q{}"), (r"(\d{4})[CF]Y00", "{}")):
        if m := re.fullmatch(pattern, code):
            text = form.format(*m.groups())
            return text if days(text) else None
    return None


def _series(params: dict[str, str]) -> list[Row]:
    """The series of the indicators that the service names, each with its 25-digit number."""
    body, _ = _ask("getIndicatorInfo", "GET_META_INDICATOR_INF", params, 86400)
    out = []
    try:
        for o in _several(body["METADATA_INF"]["CLASS_INF"]["CLASS_OBJ"]) if body else []:
            notes = {(str(n.get("@cycle")), str(n.get("@regionalRank")), str(n.get("@isSeasonal"))): n.get("@annotation") for n in _several(o.get("annotations"))}
            meaning = [f"{d.get('@name')}: {d.get('$')}" for d in _several((o.get("details") or {}).get("detail"))]
            for c in _several(o["CLASS"]):
                key = str(c["cycle"]["@code"]), str(c["RegionalRank"]["@code"]), str(c["IsSeasonal"]["@code"])
                out.append({"series": o["@code"] + "".join(f"{int(k):02d}" for k in key), "title": c["@name"], "by": CYCLES[key[0]], "for": LEVELS[key[1]], "adjusted": SEASONAL[key[2]],
                            "start": period_of(c["@fromDate"]), "end": "still published" if str(c["@toDate"]).startswith("9999") else period_of(c["@toDate"]), "unit": c.get("@unit"), "source": str(c.get("@statName") or "").strip(),
                            "note": notes.get(key), "meaning": " ".join(" ".join(meaning).split())[:1500]})
    except (KeyError, TypeError, ValueError, AttributeError):
        stop(f"{WHO} sent a list of series that Fazan cannot read: {str(body)[:200]}")
    return out


def cmd_search(a: argparse.Namespace) -> None:
    query = " ".join(a.query)
    longest = max(query.split(), key=len)  # the service looks for one piece of text; the other words are looked for here
    found = [{k: v for k, v in s.items() if k not in ("note", "meaning")} for s in _series({"SearchIndicatorWord": longest}) if matches(query, s["title"], s["source"])]
    show(sorted(found, key=lambda s: str(s["end"]), reverse=True), a.limit, f"{query!r} among the English titles of the {WHO}")


def _regions(parent: str) -> dict[str, str]:
    body, _ = _ask("getRegionInfo", "GET_META_REGION_INF", {"ParentRegionCode": parent}, 7 * 86400)
    try:
        found = {c["@regionCode"]: c["@name"] for o in _several(body["METADATA_INF"]["CLASS_INF"]["CLASS_OBJ"]) if o["@parentRegionCode"] == parent for c in _several(o["CLASS"])} if body else {}
    except (KeyError, TypeError):
        stop(f"{WHO} sent a list of regions that Fazan cannot read: {str(body)[:200]}")
    if not found:
        stop(f"{WHO} knows no region below {parent!r}: prefectures stand below {JAPAN}, cities below the number of their prefecture, such as 13000", EXIT_NOT_FOUND)
    return found


def cmd_regions(a: argparse.Namespace) -> None:
    query = " ".join(a.query)
    show([{"region": c, "name": n} for c, n in _regions(a.below).items() if matches(query, c, n)], a.limit, f"{query!r} among the regions below {a.below}")


def _chosen(level: str, text: str | None) -> list[str]:
    """The regions to ask for. None named: all of the level, except cities, of which there are too many."""
    if level == "2":
        if text and text.strip().lower() not in (JAPAN, "japan"):
            stop("this series is for the whole of Japan and has no regions: `fazan stats estat search` shows the series for prefectures and cities", EXIT_USAGE)
        return [JAPAN]
    if not text:
        if level == "4":
            stop("this series is for cities: name them with --region. `fazan stats estat regions --below 13000` lists those of a prefecture", EXIT_USAGE)
        return []
    if level == "3":
        return find_codes(Dim("region", "region", _regions(JAPAN)), text)
    codes = [c.upper() for c in words(text, "--region")]
    if bad := [c for c in codes if not re.fullmatch(r"[A-Z]{3}" if level == "1" else r"\d{5}", c)]:
        stop(f"{', '.join(bad)} is no {'country in three letters, such as ESP' if level == '1' else 'number of a city, such as 13101: `fazan stats estat regions --below 13000` lists them'}", EXIT_USAGE)
    return codes


def _figures(series: str, regions: list[str]) -> tuple[list[Row], Answer, list[str]]:
    code, key = series[:19], tuple(str(int(series[n:n + 2])) for n in (19, 21, 23))
    ask = {"IndicatorCode": code, "Cycle": key[0], "RegionalRank": key[1], "IsSeasonalAdjustment": key[2], "MetaGetFlg": "Y"}
    body, got = _ask("getData", "GET_STATS", {**ask, **({"RegionCode": ",".join(regions)} if regions else {})}, 3600)
    if body is None:
        stop(f"{WHO} has no figure of {series} for {', '.join(regions) or 'any region'}", EXIT_NOT_FOUND)
    try:
        data = body["STATISTICAL_DATA"]
        kinds = {o["@id"]: _several(o["CLASS"]) for o in _several(data["CLASS_INF"]["CLASS_OBJ"])}
        units = {c["@code"]: c.get("$") or c.get("@name") for c in kinds["unit"]}
        names = {c["@code"]: c["@name"] for c in kinds["regionCode"]}
        sources = {s["@code"]: s["$"] for s in _several(data["TABLE_INF"]["STAT_NAME"])}
        sent = _several(data["DATA_INF"]["DATA_OBJ"])
        if int(data["RESULT_INF"]["TOTAL_NUMBER"]) != len(sent):
            stop(f"{WHO} announced {data['RESULT_INF']['TOTAL_NUMBER']} figures and sent {len(sent)}: nothing was saved")
        rows = []
        for o in sent:
            v = o["VALUE"]
            if (v["@indicator"], v["@cycle"], v["@regionRank"], v["@isSeasonal"]) != (code, *key):
                stop(f"{WHO} sent another series than the one asked for: nothing was saved")
            if (period := period_of(v["@time"])) is None:
                stop(f"{WHO} sent a period that Fazan cannot read: {v['@time']!r}")
            rows.append({"series": series, "region": v["@regionCode"], "region_name": names[v["@regionCode"]], "TIME_PERIOD": period, "period_is": CYCLES[key[0]], "OBS_VALUE": v.get("$"),
                         "unit": units[v["@unit"]], "status": {"0": "", "1": "provisional"}[v["@isProvisional"]], "source": sources[v["@stat"]],
                         "note": " ".join(str(n.get("$") or "") for n in _several(o.get("CELL_ANNOTATIONS"))).strip()})
    except (KeyError, TypeError, ValueError, AttributeError):
        stop(f"{WHO} sent figures that Fazan cannot read: {str(body)[:200]}")
    return rows, got, list(dict.fromkeys(sources.values()))


def cmd_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    series = a.series.strip()
    if not re.fullmatch(r"\d{19}0[1-4]0[1-4]0[12]", series):
        stop(f"{a.series!r} is no series of the {WHO}: write the 25 digits that `fazan stats estat search` prints", EXIT_USAGE)
    about = next((s for s in _series({"IndicatorCode": series[:19]}) if s["series"] == series), None)
    if about is None:
        stop(f"{WHO} has no series {series}: `fazan stats estat search` finds one", EXIT_NOT_FOUND)
    regions = _chosen(series[22], a.region)
    if len(regions) > 50:
        stop("the service takes 50 regions at most in one question", EXIT_USAGE)
    all_rows, got, sources = _figures(series, regions)
    rows = within(all_rows, "TIME_PERIOD", a.since, a.until, WHO)
    if not rows:
        stop(f"{WHO} has figures of {series} from {all_rows[0]['TIME_PERIOD']} to {all_rows[-1]['TIME_PERIOD']}, but none from {a.since or 'the start'} to {a.until or 'the latest'}", EXIT_NOT_FOUND)
    facts = check(rows, WHO, series=["region"], wanted={"region": regions} if regions else {}, since=a.since, until=a.until)
    # Some figures come from a survey every few years: a year without one is no fault of the answer.
    if series[20] in "34" and (gaps := [n for n in facts["notes"] if " have a hole: " in n]):
        facts["years_without_a_figure"] = gaps
        facts["notes"] = [n for n in facts["notes"] if n not in gaps]
        facts["complete"] = not facts["notes"]
    more: dict[str, Any] = {"unit": about["unit"], "figures_by": about["by"], "adjusted": about["adjusted"], "from_the_survey": sources, "note_of_the_office": about["note"], "meaning": about["meaning"]}
    if early := sorted({r["TIME_PERIOD"] for r in rows if r["status"]}):
        more["provisional_periods"] = early[-24:]
    if series[20] == "4":
        more["warning"] = "these are fiscal years: 2025 goes from April 2025 to March 2026"
        info(f"WARNING: {more['warning']}", tool=TOOL)
    save(a, f"estat_{series}_{'_'.join(regions[:8])}_{a.since or ''}_{a.until or ''}", to_csv(rows), [got], facts, dataset=f"estat:{series}", title=about["title"], page=PAGE, credit=CREDIT,
         **{k: v for k, v in more.items() if v})


def add_parsers(top: Any) -> None:
    sub = top.add_parser("estat", help="Japan: main figures of its offices for the country, prefectures and cities (Statistics Dashboard)").add_subparsers(dest="cmd", required=True)
    add_search(sub, "search", "Find a series by English words of its title").set_defaults(fn=cmd_search)
    p = sub.add_parser("regions", help="Numbers of prefectures, or of the cities of one prefecture")
    p.add_argument("query", nargs="*", help="Words of the name")
    p.add_argument("--below", default=JAPAN, help="Number of a prefecture, e.g. 13000 (Tokyo); left out, the prefectures are listed. The 23 wards of Tokyo stand below 13100")
    p.add_argument("--limit", type=limit_arg, default=60)
    p.set_defaults(fn=cmd_regions)
    p = sub.add_parser("data", help="One series as CSV")
    p.add_argument("series", help="The 25 digits that `search` prints: indicator, kind of period, kind of region, adjusted or not")
    p.add_argument("--region", help="Prefectures by name or number (Tokyo-to or 13000), cities by number, countries in three letters; several with commas")
    add_period(p)
    add_out(p)
    p.set_defaults(fn=cmd_data)
