"""Decisions of supreme courts of countries whose law Fazan compares, each from the court itself: `fazan law courts search|text se ...`.

The commands and the way a decision proves itself are those of `const_courts`. What is added here: whose words a reader looks at. A Swedish law
report prints the judgments of the courts below, with their reasons, before those of the deciding court. Headings added by Fazan set them
apart, and `doubts.of_speaker` reads them.
"""
from __future__ import annotations

from collections.abc import Iterable
import json
import re
from typing import Any
from urllib.parse import quote, urlencode

from lxml import html as lxml_html

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info
from fazan.const_courts import SEPARATE, TOOL, Court, Decision, Found, Page, Query, _absent, _parts, _unread, day_in, lines_of, register
from fazan.passages import note

BELOW = "## Court below, parties or a draft, not the deciding court (heading added by Fazan)"
OWN = "## The court's own words (heading added by Fazan)"
UNMARKED = "## Speaker not marked: the court, a party or a court below (heading added by Fazan)"


def _several(court: str, asked: str, found: Iterable[tuple[str, str]]) -> None:
    die(f"the {court} has more than one decision with the number {asked}: " + "; ".join(f"{what} (ask with \"{ask}\")" for ask, what in found), EXIT_USAGE, tool=TOOL)


def _joined(text: str) -> str:
    return re.sub(r"[\s\u00a0]+", "", text).upper()


# ---------------- Sweden ----------------

SE = "https://rattspraxis.etjanst.domstol.se/api/v1/"
SE_PAGE = "https://www.domstol.se/tjanster-och-blanketter/sok-rattspraxis/"  # for people; the site has no address for one decision that lasts
SE_COURT = "Courts of Sweden"
_SE_HOVRATT = ("HSV", "HGO", "HSB", "HVS", "HNN", "HON", "HYOD")
# The series of reports, and the courts whose decisions each holds.
SE_SERIES = {
    "NJA": ("HDO",), "HFD": ("HFD",), "RÅ": ("REGR", "HFD"), "AD": ("ADO",), "MIG": ("MIOD",), "MÖD": ("MMOD", "MOD"), "PMÖD": ("PMOD",), "MD": ("MDO",),
    "RH": _SE_HOVRATT, "RK": ("KST", "KGG", "KSU", "KJO"),
}
SE_REPORT = r"(?:NJA \d{4}(?: S\. ?\d+(?: ?[A-Z])?|:\d+)|(?:HFD|RÅ) \d{4} (?:REF|NOT)\. ?\d+|AD \d{4} NR ?\d+|(?:MIG|P?MÖD|MD|RH|RK) \d{4}:\d+)"
SE_CASE = r"(?:[A-ZÅÄÖ]{1,3} ?)?\d{1,5}-\d\d"
_SE_ID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
SE_FORMS = {
    "REFERAT": "report of a decision (referat)", "NOTIS": "short report of a decision (notis)", "DOM_ELLER_BESLUT": "judgment or decision", "PROVNINGSTILLSTAND": "decision on leave to appeal",
    "FORHANDSAVGORANDE": "decision to ask the EU Court for a ruling",
}
SE_NOTE = note("Sveriges Domstolar")

# Where the deciding court begins to speak in its report. A court without a line here gets no such mark.
_SE_OWN = {
    "HDO": r"HD ?\( ?(?:(?:f\.? ?d\.?|tf\.?|dåvarande) )?(?:justitier|JustR|ordf)",
    "REGR": r"Regeringsrätten \(\d{4}-\d\d-\d\d",
    "HFD": r"Högsta förvaltningsdomstolen (?:\(\d{4}-\d\d-\d\d|meddelade den \d{1,2} \w+ \d{4} följande (?:dom|beslut))",
    "MIOD": r"(?:Kammarrätten i Stockholm, )?Migrationsöverdomstolen \(\d{4}-\d\d-\d\d",
    **dict.fromkeys(_SE_HOVRATT, r"(?:Hovrätten|HovR:n) ?\((?:tf\.? )?hovrätts"),
}
_SE_DRAFT = re.compile(r"Föredraganden\b.{0,120}\bföreslog\b")
_SE_LOWER = re.compile(r"(?:.{0,60}(?:tingsrätt|hovrätt|länsrätt|förvaltningsrätt|kammarrätt)|(?:Hovrätten|Kammarrätten|Tingsrätten|Länsrätten|Förvaltningsrätten) (?:över|i|för)\b.{0,60})$", re.I)
_SE_DISSENT = re.compile(
    r"(?:.{0,300}\b(?:var|är|voro) (?:av )?skiljaktiga?\b|skiljaktiga? mening|(?:Justitier|JustR|Hovrätts|Nämndem|Ledam|Regeringsr|Kammarrätts|Referenten).{0,200}(?:\bskiljaktiga? mening|\btill(?:ade|ägg)\b|för egen del))", re.I
)
_SE_SIGNED = re.compile(r"I avgörandet (?:har )?deltog|I avgörandet har deltagit", re.I)


def _se_get(path: str, body: dict[str, Any] | None = None) -> tuple[Any, Page]:
    url = SE + path
    status, raw, headers, final = cached_get(url, json_body=body, timeout=90.0, ttl_s=_law.FRESH_S if body is None else 0, min_interval_s=1.5, tool=TOOL)
    try:
        if status == 200:
            return json.loads(raw) if raw.strip() else None, Page(raw, headers[RETRIEVED_AT], final)
    except ValueError:
        pass
    die(f"the open data of the {SE_COURT} answered HTTP {status} without data, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)


def _se_known(rows: Any, url: str) -> list[dict[str, Any]]:
    if not isinstance(rows, list) or not all(isinstance(r, dict) and re.fullmatch(r"\d{4}-\d\d-\d\d", str(r.get("avgorandedatum"))) and r.get("id") and (r.get("domstol") or {}).get("domstolNamn") for r in rows):
        _unread(SE_COURT, url, "a record without its court or day")
    return rows


def _se_ask(words: dict[str, Any], *, size: int, page: int = 0, first: str = "", last: str = "", courts: tuple[str, ...] = (), oldest: bool = False) -> tuple[list[dict[str, Any]], int, Page]:
    span = {k: _law._iso_date(v) for k, v in (("fromDatum", first), ("toDatum", last)) if v}
    data, got = _se_get("sok", {
        "sokfras": {"andLista": [], "orLista": [], "notLista": [], "exaktFras": "", **words}, "sidIndex": page, "antalPerSida": size, "sortorder": "avgorandedatum", "asc": oldest,
        "filter": {**({"intervall": span} if span else {}), **({"domstolKodLista": list(courts)} if courts else {})},
    })
    if not isinstance(data, dict) or not isinstance(data.get("total"), int):
        _unread(SE_COURT, got.url, "no count")
    rows = _se_known(data.get("publiceringLista"), got.url)
    if data["total"] and not rows and not page:
        _unread(SE_COURT, got.url, f"{data['total']} results, none shown")
    return rows, data["total"], got


def _se_parse(asked: str) -> tuple[str, str] | None:
    """("id" | "report" | "case", the number as the courts write it)."""
    if re.fullmatch(_SE_ID, asked, re.I):
        return "id", asked.lower()
    text = re.sub(r"(?<=\d) ?s ?\.? ?(?=\d)", " s. ", re.sub(r"\s*:\s*", ":", asked))
    if m := re.fullmatch(r"(NJA|HFD|RÅ|AD|MIG|MÖD|PMÖD|MD|RH|RK) (\d{4})\b(.*)", text, re.I):
        rest = re.sub(r"^ ?(ref|not|nr)\.? ?", lambda k: f" {k[1].lower()}{'' if k[1].lower() == 'nr' else '.'} ", m[3], flags=re.I)
        number = f"{m[1].upper()} {m[2]}{rest}"
        return ("report", number) if re.fullmatch(SE_REPORT, number, re.I) else None
    m = re.fullmatch(rf"(?:mål(?:nummer|(?:et)? nr\.?)? )?({SE_CASE})", asked, re.I)
    return ("case", re.sub(r"(?<=[A-ZÅÄÖ])(?=\d)", " ", m[1].upper())) if m else None


def _se_name(r: dict[str, Any]) -> str:
    return next(iter(r.get("referatNummerLista") or []), "") or f"{r['domstol']['domstolNamn']} {', '.join(r.get('malNummerLista') or [])}".strip()


def _se_about(r: dict[str, Any]) -> str:
    return f"{r['domstol']['domstolNamn']}, {r['avgorandedatum']}, {SE_FORMS.get(r.get('publiceringsform', ''), r.get('publiceringsform', ''))}"


def _se_record(ref: tuple[str, str]) -> tuple[dict[str, Any], str]:
    """(the record of the decision, when it came)."""
    form, number = ref
    if form == "id":
        data, got = _se_get(f"publiceringar/{number}")
        rows = _se_known([data] if data else [], got.url)
    elif form == "case":
        data, got = _se_get(f"publiceringar?{urlencode({'malnummer': number, 'page': 0, 'pagesize': 20}, quote_via=quote)}")
        rows = [r for r in _se_known(data, got.url) if _joined(number) in map(_joined, r.get("malNummerLista") or [])]
    else:
        # The search finds the decisions that cite this one as well. They came later, so it stands among the oldest.
        series, year = number.split(" ")[0], int(re.search(r"\d{4}", number)[0])  # type: ignore[index]
        found, _, got = _se_ask({"exaktFras": number}, size=10, first=f"{year - 1}0101", last=f"{year}1231", courts=SE_SERIES[series], oldest=True)
        rows = [r for r in found if _joined(number) in map(_joined, r.get("referatNummerLista") or [])]
    if not rows:
        die(f"the open data of the {SE_COURT} have no decision {number}. They hold reports since 1981 and, since March 2025, the judgments of the highest courts, so this does not show that there is none", EXIT_NOT_FOUND, tool=TOOL)
    if len(rows) > 1:
        _several(SE_COURT, number, ((r["id"], f"{_se_name(r)}: {_se_about(r)}") for r in rows))
    return rows[0], got.retrieved_at


def _se_speakers(lines: list[str], code: str) -> list[str]:
    """The lines of a report, with a heading wherever another speaker begins."""
    own = re.compile(_SE_OWN.get(code) or r"(?!)")
    signed = next((n for n, line in enumerate(lines) if _SE_SIGNED.match(line)), None)
    marked = any(own.match(line) for line in lines)
    # Since about 2018 the Supreme Administrative Court opens with its own numbered paragraphs, and prints the courts below at the end.
    opens = code == "HFD" and signed is not None and any(re.match(r"1\. ", line) for line in lines[:3])
    if not marked and not opens:
        now = UNMARKED
    else:
        now = OWN if opens else BELOW
    out, home = [now], now
    for n, line in enumerate(lines):
        then = now
        if own.match(line):
            then = home = OWN
        elif home != UNMARKED and signed is not None and n > signed and now == OWN:
            then = home = BELOW
        elif home != UNMARKED and (_SE_DRAFT.match(line) or _SE_LOWER.fullmatch(line) and now != OWN):
            then = home = BELOW
        if _SE_DISSENT.match(line):
            then = SEPARATE
        if then != now:
            out.append(then)
            now = then
        out.append(line)
    return out


def _se_read(ref: tuple[str, str]) -> Decision:
    r, retrieved = _se_record(ref)
    code, name, day, form = r["domstol"].get("domstolKod", ""), r["domstol"]["domstolNamn"], r["avgorandedatum"], r.get("publiceringsform") or ""
    record = Page(json.dumps(r, ensure_ascii=False, indent=1).encode(), retrieved, f"{SE}publiceringar/{r['id']}")
    ext, files = ".json", [f for f in r.get("bilagaLista") or [] if str(f.get("filnamn", "")).lower().endswith(".pdf")]
    lines = lines_of(lxml_html.fromstring(f"<div>{r['innehall']}</div>")) if (r.get("innehall") or "").strip() else []
    if not lines and files:
        url = f"{SE}bilagor/{quote(files[0]['fillagringId'], safe='')}"
        status, body, headers, final = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL)
        if status != 200 or not body.startswith(b"%PDF"):
            die(f"the open data of the {SE_COURT} answered HTTP {status} without the PDF of this decision: {url}", EXIT_UPSTREAM, tool=TOOL)
        record, ext = Page(body, headers[RETRIEVED_AT], final), ".pdf"
        lines = [" ".join(line.split()) for line in _law.pdf_text(body).splitlines() if line.strip()]
        if len(files) > 1:
            info(f"WARNING: this decision has {len(files)} files, and only {files[0]['filnamn']} was read. The others: {', '.join(f['filnamn'] for f in files[1:])}", tool=TOOL)
    if not lines:
        _absent(SE_COURT, ref[1], record.url, "its record holds no text and no PDF")
    numbers = [*(r.get("referatNummerLista") or []), *(r.get("malNummerLista") or [])]
    text = " ".join(lines)
    named = any(_joined(n) in _joined(text) for n in numbers)
    if not named:
        info(f"WARNING: the text names none of its numbers ({', '.join(numbers)}): they stand only in the record of the courts", tool=TOOL)
    report = form in ("REFERAT", "NOTIS")
    if report:
        lines = _se_speakers(lines, code)
        if UNMARKED in lines:
            info("WARNING: it could not be read where the deciding court begins to speak in this report: see whose words you quote", tool=TOOL)
        elif BELOW in lines:
            info(f"the report also prints the courts below, the parties or a draft. Only what stands under \"{OWN[3:]}\" are the words of the deciding court", tool=TOOL)
    else:
        lines = [x for line in lines for x in ([SEPARATE, line] if _SE_DISSENT.match(line) and len(line) < 300 else [line])]
    if summary := " ".join((r.get("sammanfattning") or "").split()):
        lines.append(f"{SE_NOTE}Summary: {summary}")
    return Decision(
        _se_name(r), day, SE_FORMS.get(form, form), [f"## {name}, {_se_name(r)}", *lines], record, SE_PAGE, ext,
        {
            "court": name, "identity": "confirmed" if named else "unconfirmed", "file_numbers": ", ".join(r.get("malNummerLista") or []), "reported_as": ", ".join(r.get("referatNummerLista") or []),
            "ecli": r.get("ecliNummer"), "publication_id": r["id"], "day_read_in": "text" if day in day_in(text) or day in text else "data of the courts",
            "guiding": {"PREJUDIKAT": "yes, a precedent", "VAGLEDANDE_MEN_EJ_PREJUDICERANDE": "yes, but no precedent", "EJ_VAGLEDANDE": "no"}.get(r.get("typ", ""), r.get("typ")), "separate_opinions": lines.count(SEPARATE),
        },
    )


def _se_search(q: Query) -> Found:
    parts = _parts(q.words)
    phrases = [p.strip('"') for p in parts if p.startswith('"')]
    if len(phrases) > 1 or "*" in q.words:
        die("the search of the Swedish courts takes one phrase in quotes and any number of words, and no *", EXIT_USAGE, tool=TOOL)
    rows, total, _ = _se_ask({"andLista": [p for p in parts if not p.startswith('"')], "exaktFras": phrases[0] if phrases else ""}, size=q.limit, first=q.first, last=q.last)
    if any(q.first and r["avgorandedatum"].replace("-", "") < q.first or q.last and r["avgorandedatum"].replace("-", "") > q.last for r in rows):
        _unread(SE_COURT, SE + "sok", "decisions of other days than those asked for")
    return Found([
        {
            "id": _se_name(r), "decision_date": r["avgorandedatum"], "title": " ".join((r.get("benamning") or r.get("sammanfattning") or "").split())[:200], "type": SE_FORMS.get(r.get("publiceringsform", ""), ""),
            "court_of": r["domstol"]["domstolNamn"], "file_numbers": ", ".join(r.get("malNummerLista") or []), "citation_url": SE_PAGE, "ask": next(iter(r.get("referatNummerLista") or []), r["id"]),
        }
        for r in rows[: q.limit]
    ], total, "the newest first", "reports since 1981, judgments of the highest courts since March 2025; the title is by the editors")


COURTS = {
    "se": Court(
        "Sveriges Domstolar (Sweden)", "Swedish", "not said: open data of the courts",
        "Sveriges Domstolar, öppna data (https://www.domstol.se)", "Open data of the courts: free to use, also in services", "NJA 2020 s. 397", _se_parse, _se_read, _se_search,
        "all the words are in the decision, and other forms of a word can count too; one phrase stands in quotes",
    ),
}


def add_parser(top: Any) -> None:
    register(top, "courts", "", COURTS, "Decisions of supreme courts", {"days": "", "limit": ""})
