"""Statistics Netherlands (CBS), Statistics Canada and the UN's database of the Sustainable Development Goals, for `fazan stats`."""
from __future__ import annotations

import argparse
from datetime import date
from itertools import product
import re
from typing import Any
from urllib.parse import urlsplit

from fazan._http import EXIT_NOT_FOUND, EXIT_USAGE, info, parse_json
from fazan._stats import TOOL, Answer, Row, add_out, add_search, check, days, fetch, in_order, matches, save, show, stop, to_csv, within, year_arg
from fazan.stats_cube import Cube, Dim, add_table_commands, choose, find_codes, find_dim, finish, not_too_much, show_dims

# ---------------- Statistics Netherlands ----------------

CBS = "https://datasets.cbs.nl/odata/v1/CBS/"  # OData version 4: https://www.cbs.nl/en-gb/our-services/open-data
CBS_CREDIT = "Source: CBS (Statistics Netherlands), CC BY 4.0: say what you changed. https://www.cbs.nl/en-gb/about-us/website/copyright"
CBS_WHO = "Statistics Netherlands"


def _cbs(path: str, ttl_s: int, params: dict[str, str] | None = None) -> tuple[list[Row], list[Answer], int | None]:
    """All rows of a list, which can come in several pages, and how many the office counted."""
    got = [fetch(CBS + path, CBS_WHO, params=params, ttl_s=ttl_s, may_fail=(404,))]
    if got[0].status == 404:
        stop(f"{CBS_WHO} has no table {path.split('/')[0]}: `fazan stats cbs search` finds one, by Dutch words", EXIT_NOT_FOUND)
    rows: list[Row] = []
    count = None
    while True:
        j = parse_json(got[-1].body, CBS_WHO, tool=TOOL)
        if not isinstance(j, dict) or not isinstance(j.get("value"), list) or not all(isinstance(r, dict) for r in j["value"]):
            stop(f"{CBS_WHO} sent an unexpected answer: {str(j)[:200]}")
        rows += j["value"]
        count = j.get("@odata.count", count)
        if not (more := j.get("@odata.nextLink")):
            return rows, got, count
        if not str(more).startswith(CBS) or urlsplit(str(more)).hostname != urlsplit(CBS).hostname or len(got) > 20:
            stop(f"{CBS_WHO} sent the next page from an unexpected place: {str(more)[:200]}")
        got.append(fetch(str(more), CBS_WHO, ttl_s=ttl_s))


def cbs_period(code: str) -> str:
    """2025MM12, 2025KW03, 2025HJ01 and 2025JJ00 in the form that the periods are read in."""
    m = re.fullmatch(r"(\d{4})(MM|KW|HJ|JJ)(\d\d)", code.strip())
    if not m:
        return code
    return {"MM": f"{m[1]}M{m[3]}", "KW": f"{m[1]}Q{int(m[3])}", "HJ": f"{m[1]}H{int(m[3])}", "JJ": m[1] if m[3] == "00" else code}[m[2]]


def _cbs_describe(text: str) -> tuple[Cube, dict[str, str], dict[str, str]]:
    """The table, the code that CBS writes for each period, and the state of the figures of each period."""
    table = text.strip()
    if not re.fullmatch(r"[A-Za-z0-9_]+", table):
        stop(f"{text!r} is no table of {CBS_WHO}, such as 70675ned", EXIT_USAGE)
    about = parse_json(fetch(f"{CBS}{table}/Properties", CBS_WHO, may_fail=(404,)).body or b"{}", CBS_WHO, tool=TOOL)
    dims_, _, _ = _cbs(f"{table}/Dimensions", 3600)
    measures, _, _ = _cbs(f"{table}/MeasureCodes", 3600)
    dims, raw, state = [Dim("Measure", "Measure", {m["Identifier"]: f"{m['Title']}{' (' + m['Unit'] + ')' if m.get('Unit') else ''}" for m in measures})], {}, {}
    for d in dims_:
        codes, _, _ = _cbs(f"{table}/{d['Identifier']}Codes", 3600)
        time = d.get("Kind") == "TimeDimension"
        if time:
            raw = {cbs_period(c["Identifier"]): c["Identifier"] for c in codes}
            state = {cbs_period(c["Identifier"]): c.get("Status") or "" for c in codes}
        dims.append(Dim(d["Identifier"], d.get("Title") or d["Identifier"], {cbs_period(c["Identifier"]) if time else c["Identifier"]: c.get("Title") or "" for c in codes}, time))
    if not measures or not all(d.codes for d in dims) or not isinstance(about, dict) or about.get("Identifier", "").lower() != table.lower():
        stop(f"{CBS_WHO} sent a description of {table} that is not whole")
    facts = {"state_of_the_table": about.get("Status")} if about.get("Status") not in (None, "Regulier") else {}
    return Cube(about["Identifier"], about.get("Title") or "", dims, f"https://opendata.cbs.nl/#/CBS/nl/dataset/{about['Identifier']}/table", about.get("Modified") or "", facts), raw, state


def cmd_cbs_search(a: argparse.Namespace) -> None:
    asked = [w.replace("'", "''") for w in re.findall(r"[^\s&?#]+", " ".join(a.query).lower())]
    rows, _, count = _cbs("Datasets", 86400, {"$filter": " and ".join(f"contains(tolower(Title),'{w}')" for w in asked), "$select": "Identifier,Title,Status,Modified", "$orderby": "Modified desc",
                                               "$top": str(min(a.limit, 100)), "$count": "true"})
    show([{"table": r["Identifier"], "title": r["Title"], "status": r["Status"], "updated": (r.get("Modified") or "")[:10]} for r in rows], a.limit,
         f"{' '.join(a.query)!r} in the titles of {CBS_WHO}, which are in Dutch")
    if count and count > len(rows):
        info(f"{count} hits, the {len(rows)} changed last are shown: use more words, or raise --limit (100 at most)", tool=TOOL)


def cmd_cbs_dims(a: argparse.Namespace) -> None:
    show_dims(a, _cbs_describe(a.table)[0])


def cmd_cbs_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    cube, raw, state = _cbs_describe(a.table)
    asked, named, when, period = choose(cube, CBS_WHO, a.filter or [], a.since, a.until)
    not_too_much(asked, 100_000, CBS_WHO)
    parts = [f"{i} in ({','.join(repr(c) for c in codes)})" for i, codes in named.items()]
    if len(asked[when.id]) < len(when.codes):  # a stretch of codes can hold more periods than those asked for: they are left out below
        inside = sorted(raw[c] for c in asked[when.id])
        parts.append(f"{when.id} ge '{inside[0]}' and {when.id} le '{inside[-1]}'")
    query = {"$count": "true", **({"$filter": " and ".join(parts)} if parts else {})}
    if len(query.get("$filter", "")) > 6000:
        stop(f"--filter names too many codes for one question to {CBS_WHO}: ask in parts", EXIT_USAGE)
    found, got, count = _cbs(f"{cube.ref}/Observations", 3600, query)
    if count != len(found):
        stop(f"{CBS_WHO} announced {count} figures and sent {len(found)}: nothing was saved")
    names = {d.id: d.codes for d in cube.dims}
    rows, early = [], set()
    for o in found:
        code = {d.id: cbs_period(str(o.get(d.id))) if d is when else str(o.get(d.id)) for d in cube.dims}
        if gone := [i for i, c in code.items() if c not in names[i]]:
            stop(f"{CBS_WHO} sent {gone[0]} {code[gone[0]]}, which is not in its own list")
        if code[when.id] not in asked[when.id]:
            continue
        r: Row = {}
        for i, c in code.items():
            r |= {i: c, f"{i} (name)": names[i][c]}
        value = o.get("Value")
        rows.append({**r, "TIME_PERIOD": period[code[when.id]], "OBS_VALUE": value if value is not None else o.get("StringValue"),
                     "STATUS": "" if o.get("ValueAttribute") in (None, "None") else o["ValueAttribute"], "PERIOD_STATUS": state.get(code[when.id], "")})
        if state.get(code[when.id], "") not in ("", "Definitief"):
            early.add(period[code[when.id]])
    finish(a, "cbs", CBS_WHO, CBS_CREDIT, cube, rows, named, when, got, provisional_periods=sorted(early)[-24:])


# ---------------- Statistics Canada ----------------

WDS = "https://www150.statcan.gc.ca/t1/wds/rest/"  # Web Data Service: https://www.statcan.gc.ca/en/developers/wds/user-guide
STATCAN = "Statistics Canada"
STATCAN_CREDIT = ('Source: Statistics Canada, name of product, reference date. Reproduced and distributed on an "as is" basis with the permission of Statistics Canada. '
                  "https://www.statcan.gc.ca/en/terms-conditions/open-licence")
MOST_SERIES = 100
NO_SERIES = 2  # "Invalid cube and series combination", in the office's list of answers


def _wds(method: str, ttl_s: int, *, ask: Any = None, params: Any = None) -> tuple[Any, Answer]:
    got = fetch(WDS + method, STATCAN, params=params, ttl_s=ttl_s, may_fail=(404, 406, 409), **({"json_body": ask} if ask is not None else {}))
    if got.status == 409:
        stop(f"{STATCAN} does not answer while it updates its tables, each day from midnight to 8:30 in Ottawa: ask again later")
    if got.status != 200:
        stop(f"{STATCAN} refused the question (HTTP {got.status}): {got.said()}")
    return parse_json(got.body, STATCAN, tool=TOOL), got


def _wds_objects(j: Any, what: str) -> list[dict[str, Any]]:
    """What stands in the answer for each thing asked for. It reports a wrong number with HTTP 200."""
    if not isinstance(j, list) or not all(isinstance(x, dict) for x in j):
        stop(f"{STATCAN} sent an unexpected answer for {what}: {str(j)[:200]}")
    if failed := [x for x in j if x.get("status") != "SUCCESS" or not isinstance(x.get("object"), dict) or x["object"].get("responseStatusCode")]:
        o = failed[0].get("object")
        stop(f"{STATCAN} has no answer for {what}: {o if isinstance(o, str) else f"code {(o or {}).get('responseStatusCode')} of its list"}", EXIT_NOT_FOUND)
    return [x["object"] for x in j]


def _product(text: str) -> int:
    digits = re.sub(r"[-\s]", "", text)
    if not re.fullmatch(r"\d{8}(\d\d)?", digits):
        stop(f"{text!r} is no table of {STATCAN}: write its number, such as 18-10-0004", EXIT_USAGE)
    return int(digits[:8])  # the last two digits name a view of the same table


def _canada_describe(text: str) -> Cube:
    number = _product(text)
    j, _ = _wds("getCubeMetadata", 3600, ask=[{"productId": number}])
    o = _wds_objects(j, f"the table {number}")[0]
    if str(o.get("productId")) != str(number) or not o.get("dimension"):
        stop(f"{STATCAN} described another table than {number}: {str(o)[:200]}")
    dims = [Dim(d["dimensionNameEn"], d["dimensionNameEn"], {str(m["memberId"]): m["memberNameEn"] for m in d["member"]}) for d in sorted(o["dimension"], key=lambda d: d["dimensionPositionId"])]
    facts = {"state_of_the_table": o.get("archiveStatusEn")} if o.get("archiveStatusCode") != "2" else {}
    return Cube(str(number), o["cubeTitleEn"], dims, f"https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid={number}01", o.get("releaseTime") or "", facts)


def cmd_canada_search(a: argparse.Namespace) -> None:
    query = " ".join(a.query)
    j, _ = _wds("getAllCubesListLite", 86400)
    if not isinstance(j, list) or not j:
        stop(f"{STATCAN} sent no list of tables")
    found = [{"table": str(c["productId"]), "title": c["cubeTitleEn"], "start": (c.get("cubeStartDate") or "")[:10], "end": (c.get("cubeEndDate") or "")[:10], "archived": c.get("archived") != "2"}
             for c in j if matches(query, str(c["productId"]), c.get("cansimId") or "", c["cubeTitleEn"])]
    show(sorted(found, key=lambda c: c["archived"]), a.limit, f"{query!r} among the {len(j)} tables of {STATCAN}")


def cmd_canada_dims(a: argparse.Namespace) -> None:
    show_dims(a, _canada_describe(a.table))


def _canada_period(p: Row) -> str:
    """The period of a figure from its first day and how often the series comes."""
    day, freq = str(p.get("refPer")), p.get("frequencyCode")
    if days(day) is None or len(day) != 10:
        stop(f"{STATCAN} sent a period that Fazan cannot read: {day!r}")
    year, month, first = int(day[:4]), int(day[5:7]), day.endswith("-01")
    if freq in (6, 20) and first:
        return day[:7]
    if freq == 9 and first and month in (1, 4, 7, 10):
        return f"{year}-Q{(month + 2) // 3}"
    if freq == 11 and first and month in (1, 7):
        return f"{year}-H{(month + 5) // 6}"
    if freq == 12 and first and month == 1:
        return str(year)
    return day


def cmd_canada_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    cube = _canada_describe(a.table)
    named: dict[str, list[str]] = {}
    for f in a.filter or []:
        name, eq, values = f.partition("=")
        if not eq:
            stop(f"--filter must be DIM=VAL[,VAL], got {f!r}", EXIT_USAGE)
        d = find_dim(cube.dims, name)
        if d.id in named:
            stop(f"--filter {d.id} is given twice: write {d.id}=A,B", EXIT_USAGE)
        named[d.id] = find_codes(d, values)
    asked = {d.id: named.get(d.id, list(d.codes)) for d in cube.dims}
    series = 1
    for codes in asked.values():
        series *= len(codes)
    if series > MOST_SERIES:
        stop(f"this question is for {series} series, and Fazan asks {STATCAN} for {MOST_SERIES} at most. Nothing was asked. Add --filter: "
             f"{', '.join(f'{k} has {len(v)} values' for k, v in asked.items() if k not in named)}", EXIT_USAGE)
    where = {".".join((*combo, *["0"] * (10 - len(combo)))): combo for combo in product(*asked.values())}
    j, one = _wds("getSeriesInfoFromCubePidCoord", 86400, ask=[{"productId": int(cube.ref), "coordinate": c} for c in where])
    if not isinstance(j, list) or not all(isinstance(x, dict) and isinstance(x.get("object"), (dict, str)) for x in j):
        stop(f"{STATCAN} sent an unexpected answer: {str(j)[:200]}")
    told = [x["object"] for x in j]
    if len(told) != len(where) or (wrong := [o for o in told if not isinstance(o, dict) or o.get("responseStatusCode") not in (0, NO_SERIES)]):
        stop(f"{STATCAN} did not say for every series whether it exists: {str(wrong[0])[:200] if len(told) == len(where) else f'{len(told)} answers for {len(where)}'}")
    # Not every combination of values has a series.
    about = {o["vectorId"]: o for o in told if o["responseStatusCode"] == 0 and o.get("vectorId")}
    if not about:
        stop(f"{STATCAN} has no series for this question in table {cube.ref}", EXIT_NOT_FOUND)
    if any(str(o.get("productId")) != cube.ref or o.get("coordinate") not in where for o in about.values()):
        stop(f"{STATCAN} sent series that nobody asked for: nothing was saved")
    first, last = days(a.since)[0] if a.since else date(1800, 1, 1), days(a.until)[1] if a.until else date(date.today().year + 1, 12, 31)
    j, two = _wds("getDataFromVectorByReferencePeriodRange", 3600, params={"vectorIds": ",".join(f'"{v}"' for v in about), "startRefPeriod": first.isoformat(), "endReferencePeriod": last.isoformat()})
    objects = _wds_objects(j, f"the series of table {cube.ref}")
    if sorted(str(o.get("vectorId")) for o in objects) != sorted(map(str, about)):
        stop(f"{STATCAN} sent other series than those asked for: nothing was saved")
    sets, _ = _wds("getCodeSets", 7 * 86400)
    try:
        says = {k: {str(x[f"{k}Code"]): x[f"{k}DescEn"] for x in sets["object"][k]} for k in ("status", "symbol", "securityLevel")}
        says["scalar"] = {str(x["scalarFactorCode"]): x["scalarFactorDescEn"] for x in sets["object"]["scalar"]}
        says["uom"] = {str(x["memberUomCode"]): x["memberUomEn"] for x in sets["object"]["uom"]}
    except (KeyError, TypeError):
        stop(f"{STATCAN} sent a list of codes that Fazan cannot read")
    names = {d.id: d.codes for d in cube.dims}
    rows = []
    for o in objects:
        combo = where[about[o["vectorId"]]["coordinate"]]
        base: Row = {"vector": f"v{o['vectorId']}"}
        for d, c in zip(cube.dims, combo):
            base |= {d.id: c, f"{d.id} (name)": names[d.id][c]}
        unit = says["uom"].get(str(about[o["vectorId"]].get("memberUomCode")))
        for p in o.get("vectorDataPoint") or []:
            notes = [says[k].get(str(p.get(f"{k}Code")), str(p.get(f"{k}Code"))) for k in ("status", "symbol", "securityLevel") if p.get(f"{k}Code")]
            rows.append({**base, "TIME_PERIOD": _canada_period(p), "OBS_VALUE": p.get("value"), "MULTIPLIED_BY": says["scalar"].get(str(p.get("scalarFactorCode"))), "UNIT": unit, "STATUS": "; ".join(notes),
                         "RELEASED": p.get("releaseTime")})
    kept = within(rows, "TIME_PERIOD", a.since, a.until, STATCAN)
    if len(about) < len(where):
        info(f"{len(where) - len(about)} of the {len(where)} combinations of values have no series in this table", tool=TOOL)
    if rows and not kept:
        stop(f"{STATCAN} has no whole period from {a.since or 'the start'} to {a.until or 'the latest'} in table {cube.ref}", EXIT_NOT_FOUND)
    finish(a, "statcan", STATCAN, STATCAN_CREDIT, cube, kept, named, Dim("", "", {}), [two, one], combinations_without_a_series=len(where) - len(about))


# ---------------- UN Sustainable Development Goals ----------------

SDG = "https://unstats.un.org/sdgapi/v1/sdg/"
SDG_CREDIT = ("Source: United Nations Statistics Division, SDG Global Database, with the source that stands beside each figure. The UN allows personal, non-commercial use; "
              "for more, ask it. https://www.un.org/en/about-us/terms-of-use")


def _sdg_list(path: str, needs: str) -> tuple[list[Row], Answer]:
    got = fetch(SDG + path, "UN", ttl_s=86400)
    j = parse_json(got.body, "UN", tool=TOOL)
    if not isinstance(j, list) or not j or not all(isinstance(r, dict) and needs in r for r in j):
        stop(f"UN sent an unexpected list: {str(j)[:200]}")
    return j, got


def cmd_sdg_search(a: argparse.Namespace) -> None:
    query = " ".join(a.query)
    rows, _ = _sdg_list("Series/List", "code")
    show([{"series": r["code"], "title": r.get("description"), "indicator": r.get("indicator"), "release": r.get("release")} for r in rows if matches(query, r["code"], r.get("description") or "", " ".join(r.get("indicator") or []))],
         a.limit, f"{query!r} among the {len(rows)} series of the UN's goals")


def cmd_sdg_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    code = a.series.strip().upper()
    if not re.fullmatch(r"[A-Z0-9_]+", code):
        stop(f"{a.series!r} is no series, such as SI_POV_DAY1: `fazan stats sdg search` finds one", EXIT_USAGE)
    known, _ = _sdg_list("GeoArea/List", "geoAreaCode")
    areas = Dim("area", "area", {str(r["geoAreaCode"]): r.get("geoAreaName") or "" for r in known})
    chosen = find_codes(areas, a.area)
    got: list[Answer] = []
    sent: list[Row] = []
    while True:
        got.append(fetch(SDG + "Series/Data", "UN", params={"seriesCode": code, "areaCode": chosen, "pageSize": "1000", "page": str(len(got) + 1)}))
        j = parse_json(got[-1].body, "UN", tool=TOOL)
        if not isinstance(j, dict) or not isinstance(j.get("data"), list) or not isinstance(j.get("totalElements"), int):
            stop(f"UN sent an unexpected answer: {str(j)[:200]}")
        sent += j["data"]
        if len(got) >= (j.get("totalPages") or 0):
            break
        if len(got) >= 50:
            stop("the answer has more than 50 pages: ask for fewer areas", EXIT_USAGE)
    if len(sent) != j["totalElements"]:
        stop(f"UN announced {j['totalElements']} figures and sent {len(sent)}: nothing was saved")
    if not sent:
        stop(f"UN has no figure of {code} for {a.area}: `fazan stats sdg search` finds series, and not every one covers every area", EXIT_NOT_FOUND)
    rows = []
    split = list(dict.fromkeys(k for r in sent for k in r.get("dimensions") or {}))
    for r in sent:
        year = r.get("timePeriodStart")
        if not isinstance(year, (int, float)) or year != int(year):
            stop(f"UN sent a period that Fazan cannot read: {year!r}")
        rows.append({"series": r.get("series"), "area": str(r.get("geoAreaCode")), "area_name": r.get("geoAreaName"), **{k: (r.get("dimensions") or {}).get(k, "") for k in split}, "period": str(int(year)),
                     "value": r.get("value"), **{k.lower(): v for k, v in (r.get("attributes") or {}).items()}, "source": r.get("source"), "footnotes": " ".join(r.get("footnotes") or [])})
    kept = within(rows, "period", a.since, a.until, "UN")
    if not kept:
        stop(f"UN has figures of {code} for {a.area}, but none from {a.since or 'the start'} to {a.until or 'the latest'}", EXIT_NOT_FOUND)
    kept.sort(key=lambda r: (chosen.index(r["area"]) if r["area"] in chosen else -1, *(str(r[k]) for k in split), r["period"]))
    facts = check(kept, "UN", series=["area", *split], wanted={"series": [code], "area": chosen}, period="period", value="value", since=a.since, until=a.until)
    # Surveys are not made every year: a year without one is no fault of the answer.
    if (gaps := [n for n in facts["notes"] if " have a hole: " in n]):
        facts["years_without_a_figure"] = gaps
        facts["notes"] = [n for n in facts["notes"] if n not in gaps]
        facts["complete"] = not facts["notes"]
    kinds = {c["code"]: c["description"] for x in j.get("attributes") or [] if x.get("id") == "Nature" for c in x.get("codes") or []}
    facts["nature_of_the_figures"] = {k: kinds.get(k, k) for k in sorted({str(r.get("nature")) for r in kept})}
    if several := [k for k in split if len({r[k] for r in kept}) > 1]:
        facts["several_values_in"] = several
        info(f"the file holds several values of {', '.join(several)}: say which one you quote", tool=TOOL)
    save(a, f"sdg_{code}_{'_'.join(chosen)}_{a.since or ''}_{a.until or ''}", to_csv(kept), got, facts, dataset=f"sdg:{code}", title=sent[0].get("seriesDescription"),
         page="https://unstats.un.org/sdgs/dataportal/database", credit=SDG_CREDIT)


def add_parsers(top: Any) -> None:
    cbs = top.add_parser("cbs", help="Statistics Netherlands (CBS); titles and names are in Dutch").add_subparsers(dest="cmd", required=True)
    add_search(cbs, "search", "Find a table by the Dutch words of its title").set_defaults(fn=cmd_cbs_search)
    add_table_commands(cbs, "70675ned", cmd_cbs_dims, cmd_cbs_data)
    canada = top.add_parser("statcan", help="Statistics Canada; at most 100 series in one answer").add_subparsers(dest="cmd", required=True)
    add_search(canada, "search", "Find a table by the words of its title (list kept for a day)").set_defaults(fn=cmd_canada_search)
    add_table_commands(canada, "18-10-0004", cmd_canada_dims, cmd_canada_data)
    sdg = top.add_parser("sdg", help="UN database of the Sustainable Development Goals, by country and year").add_subparsers(dest="cmd", required=True)
    add_search(sdg, "search", "Find a series by the words of its title or its indicator, e.g. 16.1.1 (list kept for a day)").set_defaults(fn=cmd_sdg_search)
    p = sdg.add_parser("data", help="Figures of one series as CSV")
    p.add_argument("series", help="Code of the series, e.g. SI_POV_DAY1")
    p.add_argument("--area", required=True, help="Names or UN numbers of areas, e.g. Spain or 724,250; World is 1")
    p.add_argument("--since", type=year_arg, help="First year")
    p.add_argument("--until", type=year_arg, help="Last year")
    add_out(p)
    p.set_defaults(fn=cmd_sdg_data)
