"""Decisions of supreme courts of countries whose law Fazan compares, each from the court itself: `fazan law courts search|text se ...`.

The commands and the way a decision proves itself are those of `const_courts`. What is added here: whose words a reader looks at. A Swedish law
report prints the judgments of the courts below, with their reasons, before those of the deciding court. Headings added by Fazan set them
apart, and `doubts.of_speaker` reads them.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import json
import re
from typing import Any
import unicodedata
from urllib.parse import quote, urlencode, urljoin

from lxml import html as lxml_html

from fazan import _law, ie_courts, us_state_courts
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info
from fazan.const_courts import BELOW, IMAGE, OWN, SEPARATE, TOOL, Court, Decision, Found, Page, Query, _absent, _day_first, _parts, _unread, day_in, lines_of, register
from fazan.passages import note
from fazan.pdfium import Cuts

UNMARKED = "## Speaker not marked: the court, a party or a court below (heading added by Fazan)"


def _several(court: str, asked: str, found: Iterable[tuple[str, str]]) -> None:
    die(f"the {court} has more than one decision with the number {asked}: " + "; ".join(f"{what} (ask with \"{ask}\")" for ask, what in found), EXIT_USAGE, tool=TOOL)


_US_DAY = re.compile(rf"\b({'|'.join(list(_law.MONTHS)[:12])}) (\d{{1,2}}), ?(\d{{4}})\b", re.I)


def _us_days(text: str) -> list[str]:
    """The days written as May 8, 2009, in their order, as YYYY-MM-DD."""
    return [f"{m[3]}-{_law.MONTHS[m[1].lower()]:02d}-{int(m[2]):02d}" for m in _US_DAY.finditer(text)]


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
    cuts = Cuts()
    if not lines and files:
        url = f"{SE}bilagor/{quote(files[0]['fillagringId'], safe='')}"
        status, body, headers, final = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL)
        if status != 200 or not body.startswith(b"%PDF"):
            die(f"the open data of the {SE_COURT} answered HTTP {status} without the PDF of this decision: {url}", EXIT_UPSTREAM, tool=TOOL)
        record, ext = Page(body, headers[RETRIEVED_AT], final), ".pdf"
        lines = [" ".join(line.split()) for line in cuts.plain(_law.pdf_text(body)).splitlines() if line.strip()]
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
    lines = [cuts.shown(line) for line in lines]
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


# ---------------- Hong Kong ----------------

HK = "https://legalref.judiciary.hk/lrs/common/"
HK_COURT = "Judiciary of Hong Kong"
HK_EXAMPLE = "[2024] HKCFA 1"
HK_CITATION = r"\[\d{4}\] ?HK(?:CFA|CA|CFI|CT|DC|FC|LT|LDT|LAB|MAGC|MC|CRC|SCT|OAT|LAT) ?\d{1,5}"
HK_ADDRESS = r"//legalref\.judiciary\.hk/lrs//?common/(?:ju|search)/\w+\.jsp\?(?:[^#\s]*&)?DIS=(\d{1,7})(?!\d)"
_HK_CASE = re.compile(r"([A-Z]{2,5}) ?0*(\d{1,6}[A-Z]?)/((?:18|19|20)\d\d)\b")
# "Date of Judgment: 5 January 2024", in a row of a table or in one line; 判案書日期：2024年1月5日
_HK_DAY = re.compile(r"^Dates? of ([^:|]{3,90}?)\s*[:：|]+\s*(.{6,120})$|^(判案|判決|裁決|判刑|宣判|頒布|裁定|頒佈)\w{0,12}(?:日期|日子)\s*[:：|]+\s*(.{6,60})$", re.I)
_HK_JUDGE = re.compile(r"^(?:The )?(?:Hon(?:ourable)?\.? )?(?:Chief Justice|(?:Mr|Mrs|Madam|Ms|Deputy) (?:High Court )?(?:Justice|Judge)|[A-Z][\w’' .-]{1,40},? (?:J\.?A\.?|V\.?-?P\.?|C\.?J\.?(?:HC)?|P\.?J\.?|N\.?P\.?J\.?|J\.?)\b).{0,80}?:?$")


def _hk_parse(asked: str) -> tuple[str, str] | None:
    """("DIS", the number of the page) or ("citation", "[2024] HKCFA 1")."""
    if m := re.search(HK_ADDRESS, asked, re.I) or re.fullmatch(r"DIS ?=? ?(\d{1,7})", asked, re.I):
        return "DIS", m[1]
    m = re.fullmatch(r"\[?(\d{4})\]? ?(HK[A-Z]{1,5}) ?0*(\d{1,5})", asked, re.I)
    number = f"[{m[1]}] {m[2].upper()} {m[3]}" if m else ""
    return ("citation", number) if re.fullmatch(HK_CITATION, number) else None


def _hk_get(path: str) -> Page:
    status, body, headers, final = cached_get(HK + path, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    if status != 200 or b"<html" not in body[:3000].lower():
        die(f"the site of the {HK_COURT} answered HTTP {status} without a page, which says nothing about the decision: {HK}{path}", EXIT_UPSTREAM, tool=TOOL)
    return Page(body, headers[RETRIEVED_AT], final, _law._html_doc(body, headers))


def _hk_sent_on(citation: str) -> str:
    """The number of the page to which the site sends a reader of this citation, or "" when it answers with its empty page."""
    page = _hk_get(f"search/jud_search_ncn.jsp?{urlencode({'ncnValue': citation, 'ncnParagraph': '', 'ncnLanguage': 'en', 'selDatabase': 'JU'})}")
    if sent := re.search(rb"location\.href\s*=\s*\"[^\"]*[?&]DIS=(\d+)", page.body):
        return sent[1].decode()
    if (" ".join(page.doc.text_content().split()) if page.doc is not None else "") not in ("", "Legal Reference System"):
        _unread(HK_COURT, page.url, "neither a decision nor the empty page")
    return ""


def _hk_page_number(citation: str) -> str:
    """The site gives the same empty page for a citation it does not have and for a question it could not read. A citation that it has tells which."""
    if number := _hk_sent_on(citation):
        return number
    if citation == HK_EXAMPLE or not _hk_sent_on(HK_EXAMPLE):
        die(f"the site of the {HK_COURT} finds no citation at all now, which says nothing about {citation}; try again later", EXIT_UPSTREAM, tool=TOOL)
    die(f"the site of the {HK_COURT} has no page for {citation}. Not every ruling is published there, so this does not show that there is none", EXIT_NOT_FOUND, tool=TOOL)


def _hk_day(lines: list[str]) -> str:
    """The day of the judgment. A judgment can name days of hearing, of judgment and of its reasons."""
    found: dict[str, str] = {}
    for line in lines:
        if not (m := _HK_DAY.match(line)):
            continue
        what, days = (m[1] or m[3]).lower(), _law.dates_in(m[2] or m[4])
        if days and not (what.startswith("hearing") and not re.search(r"judgment|decision|ruling|sentence", what)) and "submission" not in what and "filing" not in what:
            found.setdefault("reasons" if "reason" in what and not re.search(r"judgment|decision|ruling", what.partition("reason")[0]) else "decided", _law._iso_date(days[-1]))
    return found.get("decided") or found.get("reasons", "")


def _hk_read(ref: tuple[str, str]) -> Decision:
    form, asked = ref
    number = asked if form == "DIS" else _hk_page_number(asked)
    page = _hk_get(f"ju/ju_body.jsp?{urlencode({'DIS': number, 'AH': '', 'QS': '', 'FN': '', 'currpage': 'T'})}")
    url = f"{HK}ju/ju_frame.jsp?DIS={number}&currpage=T"
    places = page.doc.xpath('//form[@name="search_body"]') if page.doc is not None else []
    if not places:
        _absent(HK_COURT, asked, url, "it has no text")
    for link in places[0].xpath('.//a[starts-with(normalize-space(), "Press Summary")]'):
        link.drop_tree()  # by the court's staff, for the press
    lines = lines_of(places[0])
    head, title = " ".join(lines[:40]), " ".join("".join(page.doc.xpath("//title/text()")).split())
    citation = asked if form == "citation" else next(iter(re.findall(HK_CITATION, " ".join(lines[:15]))), "")
    if citation and _joined(citation) not in _joined(head):
        _absent(HK_COURT, asked, url, f"its first lines do not name {citation}; it is headed {title[:80]}")
    case = _HK_CASE.match(title)
    if not citation and not case:
        _absent(HK_COURT, asked, url, "it shows neither a citation nor a case number")
    day = _hk_day(lines)
    if not day:
        _absent(HK_COURT, asked, url, "the day of the judgment could not be read in its text")
    if citation and abs(int(day[:4]) - int(citation[1:5])) > 1:
        _absent(HK_COURT, asked, url, f"its day, {day}, does not fit the year of {citation}")
    text = " ".join(lines)
    chinese = len(re.findall(r"[\u4e00-\u9fff]", text)) > len(text) / 4
    speakers = [n for n, line in enumerate(lines) if n > 5 and len(line) < 110 and _HK_JUDGE.match(line) and line.endswith((":", ")"))]
    out: list[str] = []
    for n, line in enumerate(lines):
        if n in speakers:
            out.append(SEPARATE if re.search(r"\bdissent", line, re.I) else OWN)
        out.append(line)
    if OWN not in out or SEPARATE not in out:
        out = [line for line in out if line != OWN]
    if SEPARATE not in out and re.search(r"\bdissent(?:s|ed|ing)?\b|\bby a majority\b|反對意見|異議判詞", text, re.I):
        info("WARNING: the text speaks of a dissent or a majority, and does not mark which judge it is: see whose words you quote", tool=TOOL)
    if len(speakers) > 1:
        info(f"{len(speakers)} judges speak in this judgment: name the one you quote, and see that the others agree", tool=TOOL)
    name = f"{case[1]} {case[2]}/{case[3]}" if case else ""
    return Decision(
        citation or name, day, "Judgment", [f"## Hong Kong, {citation or name}: {title}", *out], page, url,
        fields={"neutral_citation": citation, "file_numbers": name, "language": "Chinese" if chinese else "English", "separate_opinions": out.count(SEPARATE)},
    )


def _hk_search(q: Query) -> Found:
    if q.first or q.last:
        die("the search of the Judiciary of Hong Kong is not asked by days here: leave out --from and --to, and look at the day of each result", EXIT_USAGE, tool=TOOL)
    # Counted on 27 December 2026: 11 finds the words as one phrase, with quotes or without; 1 finds each of the words, in all its forms.
    phrase = q.words.startswith('"') and len(_parts(q.words)) == 1
    if '"' in q.words and not phrase:
        die("the search of the Judiciary of Hong Kong takes one phrase in quotes, or words without quotes, and not both", EXIT_USAGE, tool=TOOL)
    page = _hk_get(f"search/search_result.jsp?{urlencode({'stem': 1, 'txtselectopt': 11 if phrase else 1, 'selDatabase': 'JU', 'selall': 1, 'isadvsearch': 0, 'selallct': 1, 'txtSearch': q.words})}")
    told = " ".join(page.doc.text_content().split()) if page.doc is not None else ""
    count = re.search(r"Result: (\d+) found", told)
    if count and count[1] == "0" and "No Record Found" in told:
        return Found([], 0, "")
    rows = []
    for a in page.doc.xpath('//a[contains(@class, "result-caseno")]') if page.doc is not None else []:
        dis = re.search(r"temp(\d+)\b", a.get("href") or "")
        box = next(iter(a.xpath('ancestor::div[contains(@class, "container-fluid")][1]')), None)
        cells = [" ".join(e.text_content().split()) for e in box.xpath('.//div[contains(@class, "col-md")]')] if box is not None else []
        day = next((m for c in cells if (m := re.fullmatch(r"Date ?: ?(\d\d)/(\d\d)/(\d{4})", c))), None)
        if not dis or not day or len(cells) < 3:
            _unread(HK_COURT, page.url, "a row without its number or day")
        rows.append({
            "id": " ".join(a.text_content().split()), "decision_date": f"{day[3]}-{day[2]}-{day[1]}", "title": cells[2], "citation_url": f"{HK}ju/ju_frame.jsp?DIS={dis[1]}&currpage=T", "ask": f"DIS={dis[1]}",  # type: ignore[index]
        })
    if not count or len(rows) != min(int(count[1]), 10):
        _unread(HK_COURT, page.url, f"{count[1] if count else 'no'} results, {len(rows)} rows")
    return Found(rows[: q.limit], int(count[1]), "those that fit best first", "the first 10 at most")  # type: ignore[index]


# ---------------- Estonia ----------------

EE = "https://rikos.rik.ee/"
EE_COURT = "Supreme Court of Estonia"
EE_NUMBER = r"(?:[1-5]-\d\d-\d{1,6}(?:/\d{1,4})?|3-[1-7]-\d-\d{1,3}-\d\d)"
EE_ADDRESS = rf"//(?:rikos\.rik\.ee|(?:www\.)?riigikohus\.ee)/\S*[?&]asjaNr=({EE_NUMBER})(?![\d/-])(?:&(?:amp;)?failObjektId=(\d+))?"
_EE_FORMS = r"(kohtuotsus|(?:kohtu|eri)?määrus|otsus)"
_EE_DISSENT = re.compile(r"(?:riigikohtunik\w*\b.{0,160}\b)?(?:eriarvamus|konkureeriv arvamus)\b.{0,160}$", re.I)


def _ee_parse(asked: str) -> str | None:
    if m := re.search(EE_ADDRESS, asked, re.I):
        return m[1] + (f"#{m[2]}" if m[2] else "")
    text = re.sub(r"^(?:RK\w{2}[kom]\b\.?|(?:riigikohtu )?(?:otsus|määrus|lahend)\w*)?\s*(?:(?:asjas|kohtuasjas)\s*)?(?:nr\.?\s*)?(?=\d)", "", asked, flags=re.I)
    return re.sub(r"\s", "", text) if re.fullmatch(rf"{EE_NUMBER}(?:#\d+)?", re.sub(r"\s", "", text)) else None


def _ee_get(asked: dict[str, Any]) -> Page:
    url = f"{EE}{'LahendiOtsingEriVaade' if 'failObjektId' in asked else ''}?{urlencode(asked)}"
    status, body, headers, final = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL)
    doc = _law._html_doc(body, headers) if status == 200 and body.strip() else None
    if doc is None or not doc.xpath('//meta[@name="description"][@content="LahendiDokument"] | //*[@name="asjaNr"] | //*[contains(@class, "lahendi-erivaade__grupp")]'):
        die(f"the site of the {EE_COURT} answered HTTP {status} without a page this command knows, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)
    return Page(body, headers[RETRIEVED_AT], final, doc)


def _ee_rows(page: Page) -> tuple[list[dict[str, str]], int]:
    told = " ".join(page.doc.text_content().split())
    count = re.search(r"Tulemusi leiti kokku: (\d+)", told)
    rows = []
    for tr in page.doc.xpath("//tr[td[4]]"):
        cells = [" ".join(td.text_content().split()) for td in tr.xpath("./td")]
        day = re.fullmatch(r"(\d\d)\.(\d\d)\.(\d{4})", cells[0])
        if day and re.fullmatch(EE_NUMBER, cells[1]):
            rows.append({"id": cells[1], "decision_date": f"{day[3]}-{day[2]}-{day[1]}", "title": cells[2], "citation_url": f"{EE}?{urlencode({'asjaNr': cells[1]})}", "ask": cells[1]})
    if not count or not rows and count[1] != "0" or count[1] == "0" and "ei andud tulemusi" not in told or len(rows) != min(int(count[1]), 25):
        _unread(EE_COURT, page.url, f"{count[1] if count else 'no'} results, {len(rows)} rows")
    return rows, int(count[1])  # type: ignore[index]


def _ee_iso(day: str) -> str:
    return f"{day[6:]}-{day[3:5]}-{day[:2]}"


def _ee_case(page: Page) -> list[list[str]]:
    """The rows of the list of a case: day, number, what it is. An empty list when the page is no such list."""
    rows = [[" ".join(td.text_content().split()) for td in tr.xpath("./td")] for tr in page.doc.xpath('//*[contains(@class, "lahendi-erivaade__grupp")]//tbody/tr')]
    if any(len(c) < 4 or not re.fullmatch(r"\d\d\.\d\d\.\d{4}", c[0]) or not re.fullmatch(EE_NUMBER, c[1]) for c in rows):
        _unread(EE_COURT, page.url, "a row without its number or day")
    return rows


def _ee_read(number: str) -> Decision:
    number, _, file = number.partition("#")
    page = _ee_get({"asjaNr": number} | ({"failObjektId": file} if file else {}))
    title = " ".join("".join(page.doc.xpath("//title/text()")).split())
    if not page.doc.xpath('//meta[@name="description"][@content="LahendiDokument"]'):
        # The list of a case also names the opinions of single judges, each with a number of its own. In old cases all have the number of
        # the case, and only the number of the file tells them apart.
        rows = _ee_case(page)
        doubled = len({c[1] for c in rows}) < len(rows) and all(re.fullmatch(r"\d+", c[3]) for c in rows)
        if found := [(c[1] + (f"#{c[3]}" if doubled else ""), f"{c[2] or 'document'} of {_ee_iso(c[0])}") for c in rows] or [(r["ask"], f"{r['title'][:80]} of {r['decision_date']}") for r in _ee_rows(page)[0]]:
            _several(EE_COURT, number, dict.fromkeys(found))
        die(f"the site of the {EE_COURT} has no decision {number}. It publishes only the rulings of this court, so this does not show that no court gave one", EXIT_NOT_FOUND, tool=TOOL)
    url = page.url if file else f"{EE}?{urlencode({'asjaNr': title})}"
    if title != number and title.partition("/")[0] != number:
        _absent(EE_COURT, number, url, f"it is headed {title or 'without a number'}")
    for menu in page.doc.xpath('//*[@id="print_nupp" or @id="custom-data-container"]'):
        menu.drop_tree()
    lines = lines_of(page.doc.xpath("//body")[0])
    text = " ".join(lines)
    if title.partition("/")[0] not in " ".join(lines[:25]) or not re.search(r"riigikoh|kolleegium", text, re.I):
        _absent(EE_COURT, number, url, "its text does not carry the number and the court")
    # A row "Otsuse kuupäev | Tartu, 16. detsember 2026"; the oldest rulings write the place and the day below their title.
    # An opinion of single judges is a document of its own, without a day: its title stands in the first lines, its day in the list of the case.
    opinion = next((line for line in lines[:10] if len(line) < 200 and re.search(r"\beriarvamus|\bkonkureeriv arvamus", line, re.I)), "")
    dated = [line for line in lines[:25] if re.match(r"(?:otsuse|määruse|lahendi)\w* (?:tegemise |kuulutamise |avalikult teatavakstegemise )*(?:kuupäev|aeg)|(?:otsuse|määruse) kuupäev", line, re.I)] or [line for line in lines[:12] if len(line) < 60 and re.match(r"(?:\W*Tartu\w*\b.{0,3})?\W*\d", line)]
    if opinion:
        day = next((_ee_iso(c[0]) for c in _ee_case(_ee_get({"asjaNr": title.partition("/")[0]})) if c[1] == title and file in ("", c[3])), "")
    else:
        day = next((d for line in dated for d in day_in(line)), "")
    if not day:
        _absent(EE_COURT, number, url, "the day of the ruling could not be read")
    form = re.search(_EE_FORMS, re.sub(r"\b(\w) (?=\w\b)", r"\1", " ".join(lines[:12])), re.I)
    if opinion:
        lines, form = [SEPARATE, *lines], re.search("(eriarvamus|konkureeriv arvamus)", opinion, re.I)
    apart = [line for line in lines if re.fullmatch(rf"(?:Eriarvamus|Konkureeriv arvamus)\s+{EE_NUMBER}", line, re.I)]
    if apart:
        info(f"single judges wrote opinions of their own: {'; '.join(apart)}", tool=TOOL)
    out: list[str] = []
    for n, line in enumerate(lines):
        if n > 11 and len(line) < 200 and line not in apart and _EE_DISSENT.match(line):
            out.append(SEPARATE)
        out.append(line)
    if "/" in title and "/" not in number:
        info(f"the site gave {title} for the case {number}. The case can have other rulings: search for its number to see", tool=TOOL)
    return Decision(f"{title}#{file}" if file else title, day, form[1].capitalize() if form else "", [f"## Riigikohus, {title}", *out], page, url, fields={"separate_opinions": out.count(SEPARATE) + len(apart), "day_read_in": "list of the case" if opinion else "text"})


def _ee_search(q: Query) -> Found:
    if "*" in q.words:
        die("the search of the Supreme Court of Estonia takes no *: write the word in the form you look for", EXIT_USAGE, tool=TOOL)
    page = _ee_get({
        "tekst": q.words.replace('"', ""), "otsuseKpalgus": _day_first(q.first, "."), "otsuseKpLopp": _day_first(q.last, "."), "pageSize": 25, "kuvadaVaartus": "Pealkiri", "sortVaartus": "LahendiKuulutamiseAeg", "sortAsc": "false",
    })
    rows, total = _ee_rows(page)
    if any(q.first and r["decision_date"].replace("-", "") < q.first or q.last and r["decision_date"].replace("-", "") > q.last for r in rows):
        _unread(EE_COURT, page.url, "decisions of other days than those asked for")
    return Found(rows[: q.limit], total, "the newest first", "the first 25 at most")


# ---------------- Czechia: Supreme Court ----------------

CZ = "https://rozhodnuti.nsoud.cz/Judikatura/judikatura_ns.nsf/"
CZ_COURT = "Supreme Court of Czechia"
CZ_NUMBER = r"(?:\d{1,3} )?(?:CDO|TDO|ODO|TZ|TD|TO|TVO|ND|NS[CČ][RŘ]|ICDO|CPJN|TPJN|OPJN|PLSN|CUL|CON|TCU|TCUO|TEO|TDN|SKNO|KSEO|KSZ|NCU|NA|ZP|ZKO|ROK|SF)\w{0,2} \d{1,6}/(?:19|20)\d\d"
CZ_ECLI = r"ECLI:CZ:NS:\d{4}:(?:\d{1,3}\.)?[A-Z]+\.\d{1,6}\.(?:19|20)\d\d\.\d{1,3}"
CZ_ADDRESS = r"//rozhodnuti\.nsoud\.cz/judikatura/judikatura_ns\.nsf/\w+/([0-9A-F]{32})(?![0-9A-F])"
CZ_NOTE = note("Nejvyšší soud")


def _cz_same(one: str, other: str) -> bool:
    """The site writes NSCR for NSČR."""
    plain = str.maketrans("ŘČ", "RC")
    return _joined(one).translate(plain) == _joined(other).translate(plain)


def _cz_parse(asked: str) -> tuple[str, str] | None:
    """("page", the number of a page), ("ecli", ...) or ("case", "25 Cdo 1017/2004")."""
    if m := re.search(CZ_ADDRESS, asked, re.I) or re.fullmatch(r"([0-9A-F]{32})", asked, re.I):
        return "page", m[1].upper()
    if re.fullmatch(CZ_ECLI, asked, re.I):
        return "ecli", asked.upper()
    text = re.sub(r"^(?:sen\. ?zn\. ?|sp\. ?zn\. ?)", "", re.sub(r"\s*/\s*", "/", asked), flags=re.I)
    m = re.fullmatch(r"(?:(\d{1,3}) ?)?([^\W\d_]{2,6}) ?(\d{1,6})/((?:19|20)\d\d)", text)
    return ("case", " ".join(filter(None, (m[1], m[2], f"{m[3]}/{m[4]}")))) if m and re.fullmatch(CZ_NUMBER, " ".join(filter(None, (m[1], m[2], f"{m[3]}/{m[4]}"))), re.I) else None


def _cz_get(path: str) -> Page:
    status, body, headers, final = cached_get(CZ + path, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    doc = _law._html_doc(body, headers) if status == 200 and body.strip() else None
    if doc is None:
        die(f"the site of the {CZ_COURT} answered HTTP {status} without a page, which says nothing about the decision: {CZ}{path}", EXIT_UPSTREAM, tool=TOOL)
    return Page(body, headers[RETRIEVED_AT], final, doc)


def _cz_list(query: str, most: int) -> tuple[list[tuple[str, str]], int, str]:
    """(the number of the page and the case number of each decision, how many there are, the address)."""
    most = next(n for n in (20, 40, 80) if n >= most)  # the server breaks down when asked for fewer
    page = _cz_get("$$WebSearch1?SearchView&" + urlencode({"Query": query, "SearchMax": 1000, "SearchOrder": 4, "Start": 1, "Count": most, "pohled": 1}, quote_via=quote))
    told = " ".join(page.doc.text_content().split())
    if "Nebyly nalezeny žádné výsledky" in told:
        return [], 0, page.url
    rows = [(m[1].upper(), " ".join(a.text_content().split())) for a in page.doc.xpath('//a[@class="odk"]') if (m := re.search(r"/WebSearch/([0-9A-F]{32})", a.get("href") or "", re.I))]
    count = re.search(r"Výsledky \d+ - \d+ z (\d+)", told)
    total = int(count[1]) if count else 1 if "nalezen jeden výsledek" in told else 0
    if not total or len(rows) != min(total, most):
        _unread(CZ_COURT, page.url, f"{total or 'no'} results, {len(rows)} rows")
    return rows, total, page.url


def _cz_head(page: Page) -> dict[str, str]:
    """The table above a decision, by its labels: Soud, Datum rozhodnutí, Spisová značka, ECLI, Typ rozhodnutí ..."""
    cells = [[" ".join(td.text_content().split()) for td in tr.xpath("./td")] for tr in page.doc.xpath('//table[@id="box-table-a"]//tr')]
    return {c[0].rstrip(": "): c[1] for c in cells if len(c) == 2}


def _cz_day(head: dict[str, str]) -> str:
    m = re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", head.get("Datum rozhodnutí", ""))  # the month comes first
    return f"{m[3]}-{m[1]}-{m[2]}" if m else ""


def _cz_read(ref: tuple[str, str]) -> Decision:
    form, asked = ref
    number = asked
    if form != "page":
        *senate, kind, count = asked.split(" ") if form == "case" else ("", "")
        serial, _, year = count.partition("/")
        fields = {"spzn1": "".join(senate), "spzn2": re.sub("[Čč]", "C", re.sub("[Řř]", "R", kind)), "spzn3": serial, "spzn4": year}
        rows, total, url = _cz_list(f'[ecli]="{asked}"' if form == "ecli" else " AND ".join(f"[{k}]={v}" for k, v in fields.items() if v), 20)
        rows = rows if form == "ecli" else [r for r in rows if _cz_same(r[1], asked)]
        if not rows:
            die(f"the site of the {CZ_COURT} has no decision {asked}. It holds civil decisions since June 2000 and criminal ones since 2002, so this does not show that there is none", EXIT_NOT_FOUND, tool=TOOL)
        if len(rows) > 1:
            heads = [(n, _cz_head(_cz_get(f"WebPrint/{n}?openDocument"))) for n, _ in rows[:5]]
            _several(CZ_COURT, asked + (f" ({total}, the first five)" if len(rows) > 5 else ""), ((h.get("ECLI") or n, f"{h.get('Typ rozhodnutí', 'decision')} of {_cz_day(h)}") for n, h in heads))
        number = rows[0][0]
    page, url = _cz_get(f"WebPrint/{number}?openDocument"), f"{CZ}WebSearch/{number}?openDocument"
    head, day = _cz_head(page), ""
    for part in page.doc.xpath('//table[@id="box-table-a"] | //div[@class="tlacitko"]'):
        part.drop_tree()
    lines = lines_of(page.doc.xpath("//body")[0])
    text, name, ecli = " ".join(lines), head.get("Spisová značka") or head.get("Senátní značka", ""), head.get("ECLI", "")
    if not lines or not name or head.get("Soud") is None:
        _absent(CZ_COURT, asked, url, "it has no text, or no table with its number")
    if form == "case" and not _cz_same(name, asked) or form == "ecli" and ecli.upper() != asked:
        _absent(CZ_COURT, asked, url, f"it is headed {name}, {ecli}")
    if not (day := _cz_day(head)):
        _absent(CZ_COURT, asked, url, "its table gives no day")
    in_text = day in day_in(text)
    if not in_text:
        info(f"WARNING: the day {day} stands in the table of the page, not in the text of the decision", tool=TOOL)
    named = re.sub("Č", "C", re.sub("Ř", "R", _joined(name))) in re.sub("Č", "C", re.sub("Ř", "R", _joined(text)))
    if not named:
        info(f"WARNING: the text does not name {name}: the number stands only in the table of the page", tool=TOOL)
    court, kind = head["Soud"], head.get("Typ rozhodnutí", "")
    notes = [f"{CZ_NOTE}{label}: {head[label]}" for label in ("Právní věta", "Heslo", "Dotčené předpisy", "Kategorie rozhodnutí") if head.get(label)]
    return Decision(
        name, day, kind, [f"## {court}, {name} ({ecli})", *lines, *notes], page, url,
        fields={"court": court, "ecli": ecli, "file_numbers": name, "identity": "confirmed" if named else "unconfirmed", "day_read_in": "text and table" if in_text else "table of the page"},
    )


def _cz_search(q: Query) -> Found:
    words = " AND ".join(p if p.startswith('"') else f'"{p}"' if "*" not in p else p for p in _parts(q.words))
    days = [f"[datum_rozhodnuti]{sign}{_day_first(d, '.')}" for sign, d in ((">=", q.first), ("<=", q.last)) if d]
    rows, total, _ = _cz_list(" AND ".join([*days, f"([ARozhodnutiRT]=({words}))"]), q.limit)
    return Found(
        [{"id": name, "year_of_case": name[-4:], "title": name, "citation_url": f"{CZ}WebSearch/{number}?openDocument", "ask": number} for number, name in rows[: q.limit]], total, "in the order of the site",
        "the list of the site gives no days: --from and --to are asked of the site and not checked here" + (". The site leaves decisions out of long lists: use more words or days" if total >= 900 else ""),
    )


# ---------------- Czechia: Supreme Administrative Court ----------------

NSS = "https://vyhledavac.nssoud.cz/"
NSS_COURT = "Supreme Administrative Court of Czechia"
NSS_NUMBER = r"(?:\d{1,3} )?(?:AS|ADS|AFS|AZS|AO|ANS|APS|APRK|APRN|ARS|AVS|KSS|KSZ|KSEO|NAD|NA|KOMP|KONF|VOL|PST|A|AF|AD|AZ|CA|T)(?: |-)\d{1,5}/\d{4}(?: ?- ?\d{1,5})?"
NSS_ECLI = r"ECLI:CZ:(?:NSS|KS[A-Z]{2}|MSPH):\d{4}:(?:\d{1,3}\.)?[A-Z]{1,5}\.\d{1,5}\.\d{4}\.\d{1,5}"
NSS_ADDRESS = r"//vyhledavac\.nssoud\.cz/Dokument(?:Detail/Index|Original/(?:Index|Html|Text))/(\d{1,8})(?!\d)"


def _nss_parse(asked: str) -> tuple[str, tuple[str, ...]] | None:
    """("page", (its number,)) or ("case", (senate, register, number, year, sheet or ""))."""
    if m := re.search(NSS_ADDRESS, asked, re.I) or re.fullmatch(r"ID ?=? ?(\d{1,8})", asked, re.I):
        return "page", (m[1],)
    if re.fullmatch(NSS_ECLI, asked, re.I):
        *senate, register, number, year, sheet = asked.rpartition(":")[2].split(".")
        return "case", ("".join(senate), register.capitalize(), number, year, sheet)
    text = re.sub(r"^(?:č\. ?j\. ?|čj\. ?|sp\. ?zn\. ?)", "", re.sub(r"\s*([/-])\s*", r"\1", asked), flags=re.I)
    m = re.fullmatch(r"(?:(\d{1,3}) ?)?([^\W\d_]{1,5}) ?(\d{1,5})/(\d{4})(?:-(\d{1,5}))?", text)
    return ("case", (m[1] or "", m[2], m[3], m[4], m[5] or "")) if m and re.fullmatch(NSS_NUMBER, " ".join(filter(None, (m[1], m[2], f"{m[3]}/{m[4]}"))), re.I) else None


def _nss_name(ref: tuple[str, ...]) -> str:
    return " ".join(filter(None, (ref[0], ref[1], f"{ref[2]}/{ref[3]}"))) + (f" - {ref[4]}" if ref[4] else "")


def _nss_get(path: str) -> Page:
    status, body, headers, final = cached_get(NSS + path, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    doc = _law._html_doc(body, headers) if status == 200 and body.strip() else None
    if doc is None:
        die(f"the site of the {NSS_COURT} answered HTTP {status} without a page, which says nothing about the decision: {NSS}{path}", EXIT_UPSTREAM, tool=TOOL)
    return Page(body, headers[RETRIEVED_AT], final, doc)


def _nss_find(asked: dict[str, str]) -> tuple[list[dict[str, str]], int]:
    """One page of results, 40 at most. asked: the technical name of a field of the search form, and what to write there."""
    page = _nss_get("")
    form = next((f for f in page.doc.xpath("//form") if f.xpath('.//input[contains(@name, "vyhledavaciSekce")]')), None)
    if form is None:
        _unread(NSS_COURT, NSS, "no search form")
    sent = [(e.get("name"), "on" if e.get("type") == "checkbox" and not e.get("value") else e.value if isinstance(e.value, str) else "") for e in form.inputs if e.get("name") and e.get("type") not in ("submit", "image", "button", "reset") and (e.get("type") not in ("checkbox", "radio") or e.checked)]  # type: ignore[union-attr]
    places = {value: name.rpartition(".")[0] for name, value in sent if name.endswith("].TechnickyNazev") and "Hodnota[" in name}
    fill = {}
    for field, value in asked.items():
        there = next((n for n, _ in sent if n in (f"{places.get(field)}.HodnotaText", f"{places.get(field)}.HodnotaCislo")), None)
        if there is None:
            _unread(NSS_COURT, NSS, f"its form has no field {field}")
        fill[there] = value
    status, body, headers, final = cached_get(f"{NSS}Home/Index", body=urlencode([(n, fill.get(n, v)) for n, v in sent]).encode(), headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=90.0, min_interval_s=2.0, tool=TOOL)
    doc = _law._html_doc(body, headers) if status == 200 and body.strip() else None
    told = " ".join(doc.text_content().split()) if doc is not None else ""
    count = re.search(r"Počet nalezených záznamů: ([\d ]+)", told)
    if not count:
        _unread(NSS_COURT, final, f"HTTP {status}, no count")
    total, rows = int(count[1].replace(" ", "")), []  # type: ignore[index]
    for tr in doc.xpath('//tr[.//a[contains(@href, "/DokumentDetail/Index/")]]'):  # type: ignore[union-attr]
        cells = [" ".join(td.text_content().split()) for td in tr.xpath("./td")]
        number = re.search(r"/DokumentDetail/Index/(\d+)", " ".join(tr.xpath(".//a/@href")))[1]  # type: ignore[index]
        at = next((n for n, c in enumerate(cells) if re.fullmatch(r"\d\d\.\d\d\.\d{4}", c)), None)
        if at is None or len(cells) < at + 5:
            _unread(NSS_COURT, final, "a row without its day")
        d = cells[at]  # type: ignore[index]
        rows.append({"page": number, "day": f"{d[6:]}-{d[3:5]}-{d[:2]}", "name": re.sub(r"\s*-\s*", " - ", cells[at + 1]), "court": cells[at + 2], "form": cells[at + 3], "result": cells[at + 4]})  # type: ignore[operator]
    if len(rows) != min(total, 40):
        _unread(NSS_COURT, final, f"{total} results, {len(rows)} rows")
    return rows, total


def _nss_read(ref: tuple[str, tuple[str, ...]]) -> Decision:
    form, parts = ref
    asked = parts[0]
    if form == "case":
        asked = _nss_name(parts)
        # The register ("As") is a list of numbers in the form, so it is left out there and compared in the results.
        fields = ("oznacenivecidelenesenat", "", "oznacenivecideleneporadovecislo", "oznacenivecidelenerok", "oznacenivecidelenecislojednaci")
        rows, _ = _nss_find({f: v for f, v in zip(fields, parts) if f and v})
        rows = [r for r in rows if _joined(r["name"]).startswith(_joined(asked)) and (not parts[4] or _joined(r["name"]) == _joined(asked))]
        if not rows:
            die(f"the site of the {NSS_COURT} has no decision {asked}, so far as its search shows. That does not show that there is none", EXIT_NOT_FOUND, tool=TOOL)
        if len(rows) > 1:
            _several(NSS_COURT, asked, ((f"ID={r['page']}", f"{r['form'] or 'document'} {r['name']} of {r['day']}, {r['court']}") for r in rows[:15]))
        number = rows[0]["page"]
    else:
        number = asked
    detail, page, url = _nss_get(f"DokumentDetail/Index/{number}"), _nss_get(f"DokumentOriginal/Html/{number}"), f"{NSS}DokumentDetail/Index/{number}"
    told = " ".join(detail.doc.text_content().split())
    name = re.search(r"Číslo jednací : (.+?) (?=Spisová značka|Podána|Datum|Citace|Napaden|Stav)", told)
    day = re.search(r"Datum vydání rozhodnutí : (\d\d)\.(\d\d)\.(\d{4})", told)
    ecli = re.search(r"ECLI : (ECLI:CZ:[\w.:]+)", told)
    court = re.search(r"Soud \(senát\) : (.+?) (?=Soudce|Označení|Sb NSS|ECLI)", told)
    if not name or not day or not court:
        _absent(NSS_COURT, asked, url, "its page gives no number, day or court")
    title, decided = re.sub(r"\s*-\s*", " - ", name[1]), f"{day[3]}-{day[2]}-{day[1]}"  # type: ignore[index]
    if form == "case" and not _joined(title).startswith(_joined(asked)):
        _absent(NSS_COURT, asked, url, f"it is headed {title}")
    lines = lines_of(page.doc.xpath("//body")[0])
    arms = next((n for n, line in enumerate(lines[:4]) if line.startswith("[OBRÁZEK]")), None)
    if arms is not None:  # the coat of arms above the text
        lines[arms] = lines[arms].removeprefix("[OBRÁZEK]").strip()
    lines = [line.replace("[OBRÁZEK]", IMAGE) for line in lines if line]
    text = " ".join(lines)
    if len(text) < 100:
        _absent(NSS_COURT, asked, url, "it has no text")
    bare = title.partition(" - ")[0]
    if _joined(bare) not in _joined(" ".join(lines[:8])) and _joined(bare) not in _joined(text):
        _absent(NSS_COURT, asked, url, f"its text does not name {bare}")
    if (in_text := decided in day_in(text)) is False:
        info(f"WARNING: the day {decided} stands on the page about the decision, not in its text", tool=TOOL)
    where = court[1]  # type: ignore[index]
    if own := re.search(r"\bNSS\b", where):
        where = f"Nejvyšší správní soud ({where})"
    out: list[str] = []
    for n, line in enumerate(lines):
        if n > 10 and re.match(r"\W*(?:Odlišné stanovisko|Disent)\b.{0,160}$", line, re.I):
            out.append(SEPARATE)
        out.append(line)
    if not own:
        info(f"this is a decision of a lower court, {where}, not of the {NSS_COURT}", tool=TOOL)
    kind = re.search(r"Druh dokumentu : (\w+)", told)
    return Decision(
        title, decided, kind[1] if kind else "", [f"## {where}, {title}", *out], page, url,
        fields={"court": where, "ecli": ecli[1] if ecli else None, "file_numbers": title, "day_read_in": "text" if in_text else "page about the decision", "separate_opinions": out.count(SEPARATE)},
    )


def _nss_search(q: Query) -> Found:
    if q.first or q.last:
        die(f"the search of the {NSS_COURT} is not asked by days here: leave out --from and --to, and look at the day of each result", EXIT_USAGE, tool=TOOL)
    rows, total = _nss_find({"textDokumentu": q.words})
    return Found(
        [{"id": r["name"], "decision_date": r["day"], "title": ", ".join(filter(None, (r["form"], r["result"]))), "court_of": r["court"], "citation_url": f"{NSS}DokumentDetail/Index/{r['page']}", "ask": f"ID={r['page']}"} for r in rows[: q.limit]],
        total, "the newest first", "the first 40 at most; the regional courts are in the list too, and senat NSS stands for the Supreme Administrative Court",
    )


# ---------------- United States: Board of Immigration Appeals and Attorney General ----------------

BIA = "https://www.justice.gov"
BIA_COURT = "US Board of Immigration Appeals"
BIA_NUMBER = r"\d{1,2} ?I\.? ?(?:&|AND) ?N\.?,? ?DEC\.? ?\d{1,4}"
BIA_NOTE = note("Justice Department list")
BIA_LATER = "a later decision, a court of appeals or a change of the law can have overruled this one, for the whole country or for one circuit: look for that before you rely on it"
_BIA_CITE = re.compile(r"\b(\d{1,2}) I ?&? ?N (?:Dec\.? ?)?(\d{1,4})\b")
_BIA_BY = {"BIA": "Board of Immigration Appeals", "A.G.": "Attorney General", "AAO": "Administrative Appeals Office", "DIR": "Director of the Executive Office for Immigration Review"}
_BIA_TREATED = re.compile(r"\b(?:overrul|supersed|vacat|modif|withdr[ae]w|revers|abrogat|disapprov|stayed|no longer|clarif|limited)\w*", re.I)
_BIA_SEPARATE = re.compile(r"(?:(?:PARTIALLY |PARTLY )?(?:CONCURRING|DISSENTING)\b.{0,40}\bOPINION\b|(?-i:[A-Z][A-Z' -]{2,40}), (?:[\w ]{0,60}), (?:concurring|dissenting)\b).{0,120}$", re.I)
_BIA_FIRST, _BIA_FEW = 10, 8  # the site lists no volume before 10 by its number; and how many of the newest volumes are read in one run


@dataclass(frozen=True)
class _Entry:
    """A decision in the list of a volume."""

    volume: int
    page: int
    name: str
    by: str  # "BIA", "A.G." ...
    year: str
    told: str  # what the list adds in brackets, such as "overruled in part by ..."
    serial: str  # the number of the interim decision
    file: str
    summary: str

    @property
    def id(self) -> str:
        return f"{self.volume} I&N Dec. {self.page}"


def _bia_parse(asked: str) -> tuple[int, int] | None:
    m = re.fullmatch(rf"(?:(?:in re|matter of)?\b.{{0,120}}?,? )?({BIA_NUMBER})(?:, \d{{1,4}}(?:[-–]\d{{1,4}})?)?(?: \([^()]{{2,30}}\))?", asked, re.I)
    found = re.findall(r"\d+", m[1]) if m else []
    return (int(found[0]), int(found[1])) if found else None


def _bia_volume(volume: int) -> tuple[list[_Entry], str]:
    """(the decisions of a volume, the address of its list). No decisions: the volume has none yet, or no list."""
    url = f"{BIA}/eoir/{'' if volume > 26 else 'precedent-decisions-'}volume-{volume}"
    status, body, headers, _ = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL)
    doc = _law._html_doc(body, headers) if status in (200, 404) and body.strip() else None
    title = " ".join("".join(doc.xpath("//head/title/text()")).split()) if doc is not None else ""
    if "Page not found" in title:
        return [], url
    if status != 200 or not title.endswith(f"Volume {volume}"):
        die(f"the site of the US Justice Department answered HTTP {status} without the list of volume {volume}, which says nothing about its decisions: {url}", EXIT_UPSTREAM, tool=TOOL)
    out: list[_Entry] = []
    for part in doc.xpath('//*[contains(@class, "field_body")]//*[self::tr or self::p or self::li][not(ancestor::tr)]'):  # type: ignore[union-attr]
        text = " ".join(part.text_content().split())
        links = [a for a in part.xpath(".//a[@href]") if re.search(r"\.pdf\b|/(?:dl|download)\b", a.get("href"))]
        m = re.match(r"(.*?),? ?(\d{1,2}) I ?&? ?N ?(?:Dec\.? ?)?(\d{1,4}) ?\(([^()]*?) ?(\d{4})\) ?(.*?) ?(?:ID ?)?(\d{3,4}) ?\(?I?P[DF]", text) if part.tag == "tr" and links else None
        if m and int(m[2]) == volume:
            told = re.sub(r"^\(([^()]*(?:\([^()]*\)[^()]*)*)\)$", r"\1", m[6].strip(" ,"))
            by = next((b for b in _BIA_BY if m[4].startswith(b.rstrip("."))), m[4])
            # A row can also link the decision that vacated this one, so the link with the number of the decision counts.
            file = next((a for a in links if m[7] in a.text_content()), links[-1]).get("href")
            out.append(_Entry(volume, int(m[3]), m[1].strip(" ,"), by, m[5], told, m[7], file, ""))
        elif out and text and part.tag != "tr":
            out[-1] = replace(out[-1], summary=f"{out[-1].summary} {text}".strip())
    if not out and doc.xpath('//*[contains(@class, "field_body")]//a[contains(@href, ".pdf") or contains(@href, "/dl")]'):  # type: ignore[union-attr]
        _unread(BIA_COURT, url, "no row with a citation")
    return out, url


def _bia_newest() -> list[tuple[list[_Entry], str]]:
    """The newest volumes, the last one first."""
    out = []
    for volume in range(29, 60):
        rows, url = _bia_volume(volume)
        if not rows:
            break
        out.append((rows, url))
    if not out:
        _unread(BIA_COURT, f"{BIA}/eoir/volume-29", "the list of volume 29 is empty")
    last = out[-1][0][0].volume
    out += [_bia_volume(v) for v in range(28, last - _BIA_FEW, -1)]
    return sorted(out, key=lambda v: -v[0][0].volume if v[0] else 0)


def _bia_said(entry: _Entry, volumes: Iterable[list[_Entry]]) -> list[str]:
    """What the lists say about a decision in the entries of others, where a word such as "overruled" stands near its citation."""
    out = []
    for other in (e for rows in volumes for e in rows if e.id != entry.id):
        for m in _BIA_CITE.finditer(other.summary):
            near = other.summary[max(0, m.start() - 250) : m.end() + 250]
            if (int(m[1]), int(m[2])) == (entry.volume, entry.page) and _BIA_TREATED.search(near):
                out.append(f"{other.name}, {other.id} ({other.by} {other.year}): ... {near.strip()} ...")
                break
    return out


def _bia_lines(text: str, entry: _Entry) -> tuple[list[str], str]:
    """(the lines of a decision, its headnotes). The line on top of each page and the page numbers are left out, so that a sentence can go over a page."""
    lines = [x for line in text.replace("\f", "\n").splitlines() if (x := " ".join(line.split()))]
    running = re.compile(rf"(?:Cite as {entry.volume} I&N Dec\.? {entry.page} .{{0,40}}?)?(?:Interim Decision ?\W? ?{entry.serial})?")
    out: list[str] = []
    page = entry.page
    for n, line in enumerate(lines):
        if line == str(page):  # the pages are counted, so that no other number is taken for one
            page += 1
        elif not (n > 8 and running.fullmatch(line) or line == "Page" and lines[n + 1 : n + 2] == [str(page)]):
            out.append(line)
    counsel = next((n for n, line in enumerate(out[:120]) if re.match(r"(?:ON BEHALF OF|FOR (?:THE )?(?:RESPONDENT|APPLICANT|PETITIONER|APPELLANT|DEPARTMENT|SERVICE)|BEFORE:|BEFORE THE ATTORNEY GENERAL)", line, re.I)), 0)
    office = next((n for n, line in enumerate(out[:counsel]) if re.fullmatch(r"(?:Board of Immigration Appeals|Office of the Attorney General)", line)), None)
    if office is None or office + 1 >= counsel:
        return out, ""
    return out[: office + 1] + out[counsel:], " ".join(out[office + 1 : counsel])


def _bia_read(ref: tuple[int, int]) -> Decision:
    volume, number = ref
    asked = f"{volume} I&N Dec. {number}"
    if volume < _BIA_FIRST:
        die(f"the Justice Department has no list of volume {volume} by its number: ask the user to open {BIA}/eoir/ag-bia-decisions or a law library for {asked}", EXIT_NOT_FOUND, tool=TOOL)
    newest = _bia_newest()
    rows, url = next(((r, u) for r, u in newest if r and r[0].volume == volume), None) or _bia_volume(volume)
    entry = next((e for e in rows if e.page == number), None)
    if entry is None:
        inside = max((e for e in rows if e.page < number), key=lambda e: e.page, default=None)
        hint = f" A decision is asked for by its first page; before this page begins {inside.id}, {inside.name}" if inside else ""
        die(f"the list of volume {volume} has no decision that begins on page {number}: {url}.{hint}", EXIT_NOT_FOUND, tool=TOOL)
    file = urljoin(BIA, entry.file)  # type: ignore[union-attr]
    status, body, headers, final = cached_get(file, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL)
    if status != 200 or not body.startswith(b"%PDF"):
        die(f"the site of the US Justice Department answered HTTP {status} without the PDF of {asked}: {file}", EXIT_UPSTREAM, tool=TOOL)
    lines, headnotes = _bia_lines((cuts := Cuts()).plain(_law.pdf_text(body)), entry)  # type: ignore[arg-type]
    head = " ".join(lines[:40])
    named = (volume, number) in {(int(a), int(b)) for a, b in _BIA_CITE.findall(head)} or bool(re.search(rf"Interim Decision ?#? ?{entry.serial}\b", " ".join(lines), re.I))  # type: ignore[union-attr]
    # "Decided May 2, 2007, as amended June 1, 2007": the later day is that of the text.
    days = [d for line in lines[:60] if re.search(r"\b(?:Decided|Dated|Amended)\b", line, re.I) for d in _us_days(line)]
    day = next((d for d in reversed(days) if d[:4] == entry.year), "")  # type: ignore[union-attr]
    if not lines or not day:
        why = f"no day of {entry.year}, the year in the list, can be read in it" if lines else "it has no text"  # type: ignore[union-attr]
        _absent(BIA_COURT, asked, file, f"{why}. Old volumes are scans with wrong letters: a person can read the PDF, and save it with `fazan sources add`")
    if not named:
        info(f"WARNING: the text does not name {asked}: the citation stands only in the list of the Justice Department. Compare name and day: {entry.name}, {day}", tool=TOOL)  # type: ignore[union-attr]
    if volume < 21:
        info("WARNING: this is a scan, and its letters were read by a machine: compare each quotation with the PDF", tool=TOOL)
    out: list[str] = []
    for n, line in enumerate(lines):
        if n > 12 and _BIA_SEPARATE.match(line):
            out.append(SEPARATE)
        out.append(line)
    if out.count(SEPARATE) < len(re.findall(r"\b(?:Concurring|Dissenting)\b.{0,40}?Opinion:", " ".join(lines[:80]), re.I)) or SEPARATE not in out and re.search(r"\b(?:Concurring|Dissenting)\b.{0,40}Opinion\b", " ".join(lines[:80]), re.I):
        info("WARNING: single members wrote opinions of their own, and the place where they begin was not found: see whose words you quote", tool=TOOL)
    read = [r for r, _ in newest if r and r[0].volume >= volume]
    said = list(dict.fromkeys(_bia_said(entry, [rows, *read])))  # type: ignore[arg-type]
    notes = [f"{BIA_NOTE}{t}" for t in (*([f"The entry of this decision adds: {entry.told}"] if entry.told else []), *(f"Another entry names this decision: {s}" for s in said))]  # type: ignore[union-attr]
    notes += [f"{note('Headnotes')}{headnotes}"] if headnotes else []
    lists = f"the lists of volume {volume}" + (f" and of volumes {max(volume + 1, read[-1][0].volume)} to {read[0][0].volume}" if read and read[0][0].volume != volume else "")
    if entry.told or said:  # type: ignore[union-attr]
        info(f"WARNING: {lists} say more about this decision; read it before you rely on it: " + " | ".join(filter(None, (entry.told, *said))), tool=TOOL)  # type: ignore[union-attr]
    else:
        info(f"{lists} do not say that {asked} was overruled or changed. They name only what the Board or the Attorney General did", tool=TOOL)
    info(f"WARNING: {BIA_LATER}", tool=TOOL)
    by = _BIA_BY.get(entry.by, entry.by)  # type: ignore[union-attr]
    return Decision(
        asked, day, "precedent decision", [f"## {by}, Matter of {entry.name}, {asked} ({entry.by} {entry.year})", *map(cuts.shown, out), *notes], Page(body, headers[RETRIEVED_AT], final), file, ".pdf",  # type: ignore[union-attr]
        {
            "court": by, "parties": f"Matter of {entry.name}", "identity": "confirmed" if named else "unconfirmed", "interim_decision": entry.serial, "separate_opinions": out.count(SEPARATE),  # type: ignore[union-attr]
            "gaps": [f"{asked}: {BIA_LATER}"], "told_later": list(filter(None, (entry.told, *said))),  # type: ignore[union-attr]
        },
    )


def _bia_search(q: Query) -> Found:
    if q.first or q.last:
        die("the lists of the Justice Department give only the year of a decision: leave out --from and --to", EXIT_USAGE, tool=TOOL)
    if "*" in q.words:
        die("this search takes no *: write the beginning of the word, which is enough", EXIT_USAGE, tool=TOOL)
    words = [re.compile(rf"(?<!\w){re.escape(p.strip(chr(34)))}", re.I) for p in _parts(q.words)]
    volumes = [rows for rows, _ in _bia_newest() if rows]
    found = [e for rows in volumes for e in rows if all(w.search(f"{e.name} {e.id} {e.summary}") for w in words)]
    return Found(
        [{"id": e.id, "year": e.year, "title": f"Matter of {e.name} ({e.by} {e.year})", "summary": e.summary[:300], **({"list_says": e.told} if e.told else {}), "citation_url": urljoin(BIA, e.file), "ask": e.id} for e in found[: q.limit]],
        len(found), "the newest first", f"only volumes {volumes[-1][0].volume} to {volumes[0][0].volume} were searched, {volumes[-1][0].year} to today; the summary is not the decision",
    )


# ---------------- Belgium ----------------

BE = "https://juportal.be/content/"
BE_COURT = "Belgian case law database Juportal"
BE_ECLI = r"ECLI:BE:[A-Z0-9]{2,8}:\d{4}:[A-Z]{2,5}\.[0-9A-Z]+(?:\.[0-9A-Z]+)*"
BE_ADDRESS = rf"//(?:www\.)?juportal(?:\.just\.fgov)?\.be/content/({BE_ECLI}(?:/(?:NL|FR|DE))?)"
BE_NOTE = note("Juportal")
ADVICE = "## Advice of the advocate general, not the decision of the court (heading added by Fazan)"
_BE_TONGUES = {"nl": "Dutch", "fr": "French", "de": "German"}
# Whose words follow. The Court of Cassation prints the grounds of the party, with the judgment below, before its decision, and often the whole request after it.
# The Constitutional Court writes the views of the parties under A, its own under B.
_BE_THEIRS = re.compile(r"(?:[IVX]+\W+)?(?:(?:de |het |les? |la |das )?(?:(?:cassatie)?middel(?:en)?|(?:voorziening|moyens?|griefs?|grieven)(?: (?:de |en |in )?cassatie| de cassation)?)|(?:requête|pourvoi|mémoire)(?: en cassation)?|verzoekschrift|voorziening(?: in cassatie)?|kassationsmittel)\W*$|A\.1\b.*|-? ?A ?-?$", re.I)
_BE_OWN = re.compile(r"(?:[IVX]+\W+)?(?:(?:de )?(?:beslissing|beoordeling)(?: van het hof)?|la décision de la cour|(?:appréciation|décision)(?: de la cour)?|entscheidung des (?:gerichts)?hofe?s)\W*$|B\.1\b.*|-? ?B ?-?$", re.I)
_BE_SIGNED = re.compile(r"(?:Dit arrest is gewezen|Aldus (?:geoordeeld|gewezen|uitgesproken)|Ainsi (?:jugé|rendu|prononcé))\b", re.I)


def _be_parse(asked: str) -> tuple[str, str] | None:
    """(the ECLI, the language asked for or "")."""
    text = m[1] if (m := re.search(BE_ADDRESS, asked, re.I)) else asked
    if m := re.fullmatch(rf"({BE_ECLI})(?:[/ ](NL|FR|DE))?", text, re.I):
        return m[1].upper(), (m[2] or "").lower()
    m = re.fullmatch(r"(?:https?://(?:\w+\.)?const-court\.be/|(?:(?:GwH|Grondwettelijk Hof|Cour constitutionnelle|C\. ?const\.)\b.{0,30}?)?(?:(?:arrest|arrêt) )?(?:n[r°o]\.? ?)?)0*(\d{1,3})/((?:19|20)\d\d)(?:\.pdf(?:\?lang=(nl|fr|de))?|[/ ](NL|FR|DE))?", text, re.I)
    return (f"ECLI:BE:GHCC:{m[2]}:ARR.{int(m[1]):03d}", (m[3] or m[4] or "").lower()) if m else None


def _be_speakers(lines: list[str], court: str) -> list[str]:
    """The lines of a decision of the Court of Cassation or the Constitutional Court, with a heading wherever another speaker begins."""
    out, now, signed = [], "", False
    for line in lines:
        then = now
        if _BE_SIGNED.match(line):
            signed = True
        elif len(line) < 90 or re.match(r"[AB]\.1\b", line):
            if _BE_THEIRS.match(line) and (court == "GHCC") == bool(re.match(r"-? ?A\b", line)):
                then = BELOW
            elif not signed and _BE_OWN.match(line) and (court == "GHCC") == bool(re.match(r"-? ?B\b", line)):
                then = OWN
        if then != now:
            out.append(then)
            now = then
        out.append(line)
    return out if OWN in out else [UNMARKED, *lines]


def _be_read(ref: tuple[str, str]) -> Decision:
    ecli, wish = ref
    url = f"{BE}{ecli}{f'/{wish.upper()}' if wish else ''}"
    status, body, headers, final = cached_get(url, timeout=45.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    if status == 404 and re.search(rb"ECLI number \S+ NOT FOUND", body):
        die(f"Juportal has no decision {ecli}. Each court chooses what it publishes there, so this does not show that there is none", EXIT_NOT_FOUND, tool=TOOL)
    doc = _law._html_doc(body, headers) if status == 200 and body.strip() else None
    boxes = {" ".join(b.xpath("string(./legend)").split()): b for b in doc.xpath("//fieldset")} if doc is not None else {}
    first = next(iter(boxes), "")
    if not re.search(r"\b(?:van|du|vom) .*\d{4}$", first):
        die(f"Juportal answered HTTP {status} without a page this command knows, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)
    cells = [[" ".join(td.text_content().split()) for td in tr.xpath("./td")] for tr in boxes[first].xpath(".//tr")]
    head = {c[0].rstrip(" :"): c[1] for c in cells if len(c) == 2}
    tongue = (doc.xpath("string(/html/@lang)") or "").lower()[:2]  # type: ignore[union-attr]
    if ecli not in map(str.upper, head.values()):
        _absent(BE_COURT, ecli, url, "its table names another number")
    if wish and tongue != wish:
        _absent(BE_COURT, ecli, url, f"it has no {_BE_TONGUES[wish]} text. Ask without a language")
    days = _law.dates_in(first)
    if not days:
        _absent(BE_COURT, ecli, url, "its heading gives no day")
    day = _law._iso_date(days[0])
    place = next((b for name, b in boxes.items() if re.match(r"(?:Tekst van|Texte d|Text de|Wortlaut)", name)), None)
    for part in place.xpath('./legend | .//p[.//a[contains(@href, "/JUPORTAwork/")]]') if place is not None else []:
        part.drop_tree()
    lines = [line for line in lines_of(place) if not re.fullmatch(r"_+", line)] if place is not None else []
    if not lines:
        _absent(BE_COURT, ecli, url, "it holds a summary and no text of the decision. The PDF on that page can hold it")
    court = " ".join(doc.xpath("string(//fieldset[1]/preceding-sibling::div[.//img][1])").split()) or ecli.split(":")[2]  # type: ignore[union-attr]
    code, kind = ecli.split(":")[2], ecli.split(":")[4].partition(".")[0]
    number = next((v for k, v in head.items() if re.search(r"r[oô]l|arr[eê]", k, re.I)), "")
    versions = next((v for k, v in head.items() if re.match(r"versi|fassung", k, re.I)), "")
    original = m[1].lower() if (m := re.search(r"origin\w* (NL|FR|DE)", versions, re.I)) else ""
    text = " ".join(lines)
    named = bool(number) and any(_joined(n) in _joined(text) for n in re.split(r"[,;] ?", number)) or ecli in text
    if not named:
        info(f"WARNING: the text does not name {number or ecli}: the number stands only in the table of the page", tool=TOOL)
    in_text = day in day_in(text)
    if not in_text:
        info(f"WARNING: the day {day} stands in the table of the page, and could not be read in the text of the decision", tool=TOOL)
    if original:
        info(f"WARNING: this is a translation. The original is {_BE_TONGUES.get(original, original)}: ask for \"{ecli} {original.upper()}\" and quote that", tool=TOOL)
    if kind == "CONC":
        lines = [ADVICE, *lines]
        info("WARNING: this is the advice of an advocate general, not the decision: never quote it as the court", tool=TOOL)
    else:
        lines = _be_speakers(lines, code) if code in ("GHCC", "CASS") else [UNMARKED, *lines]
        if UNMARKED in lines:
            info("WARNING: Fazan cannot tell in this decision where the court itself begins to speak: see whose words you quote", tool=TOOL)
        else:
            info(f"the decision also prints what the parties and the courts below said. Only what stands under \"{OWN[3:]}\" are the words of the deciding court", tool=TOOL)
    linked = " ".join(next((b for name, b in boxes.items() if re.match(r"(?:Gerelateerde|Publications? li|Publication\(s\)|Verbundene)", name)), lxml_html.fromstring("<p/>")).text_content().split())
    later = m[1].strip() if (m := re.search(r"(?:zie ook recenter|voir plus récemment|siehe neuer\w*) ?: ?((?:ECLI:[\w.:]+ ?)+)", linked, re.I)) else ""
    cited = m[1].strip() if (m := re.search(r"(?:geciteerd door|cité par|zitiert (?:von|durch)) ?: ?((?:ECLI:[\w.:]+ ?)+)", linked, re.I)) else ""
    if later:
        info(f"WARNING: Juportal points to a more recent decision on the same question: {later}. Read it before you rely on this one", tool=TOOL)
    notes = [f"{BE_NOTE}Summary: {' '.join(b.text_content().split()).removeprefix(name).strip()}" for name, b in boxes.items() if name.startswith(("Fiche", "Karte"))]
    notes += [f"{BE_NOTE}{what}: {found}" for what, found in (("More recent decision", later), ("Cited by", cited)) if found]
    return Decision(
        f"{ecli} {tongue.upper()}", day, first.partition(" van ")[0].partition(" du ")[0].partition(" vom ")[0], [f"## {court}, {number or ecli} ({ecli})", *lines, *notes], Page(body, headers[RETRIEVED_AT], final), f"{BE}{ecli}/{tongue.upper()}",
        fields={
            "court": court, "ecli": ecli, "file_numbers": number, "language": _BE_TONGUES.get(tongue, tongue), "translation_of": _BE_TONGUES.get(original), "identity": "confirmed" if named else "unconfirmed",
            "day_read_in": "text and table" if in_text else "table of the page",
            "told_later": [f"Juportal points to a more recent decision on the same question: {later}"] if later else [], "gaps": [f"this is a translation, and the original is {_BE_TONGUES.get(original, original)}: quote the original"] if original else [],
        },
    )


def _be_search(q: Query) -> Found:
    die("Juportal asks for a confirmation that you are no robot before it searches, so Fazan does not search there: ask the user to search at https://juportal.be/zoekmachine/zoekformulier, and read the decision here by its ECLI", EXIT_USAGE, tool=TOOL)


# ---------------- WIPO: domain name disputes ----------------

WIPO = "https://www.wipo.int/amc/en/domains/"
WIPO_COURT = "WIPO Arbitration and Mediation Center"
WIPO_NUMBER = r"D[A-Z]{0,5}(?:199|20\d)\d-\d{4}"
WIPO_ADDRESS = rf"//www\.wipo\.int/amc/en/domains/(?:search/(?:text|case)\.jsp\?(?:\S*&)?case=|decisions/\w+/\d{{4}}/)({WIPO_NUMBER})(?!\d)"
_WIPO_THEIRS = re.compile(r"\d\. .*(?:contention|argument|alegacion|alegaç|prétention|moyens des parties|vorbringen|vortrag|主張|主张|주장)", re.I)


def _wipo_parse(asked: str) -> str | None:
    m = re.search(WIPO_ADDRESS, asked, re.I) or re.fullmatch(rf"(?:(?:WIPO )?(?:case )?(?:no\.? ?)?)?({WIPO_NUMBER})", asked, re.I)
    return m[1].upper() if m else None


def _wipo_get(path: str) -> tuple[int, Page, dict[str, str]]:
    status, body, headers, final = cached_get(WIPO + path, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    return status, Page(body, headers[RETRIEVED_AT], final, _law._html_doc(body, headers) if body.strip() and not body.startswith(b"%PDF") else None), headers


def _wipo_speakers(lines: list[str]) -> list[str]:
    """The lines of a decision, with a heading before the part that tells what the parties say, and one before the part behind it."""
    parts, last = [], 0
    for n, line in enumerate(lines):
        if (m := re.match(r"(\d)\. ?\S", line)) and int(m[1]) == last + 1 and len(line) < 90 and not line.endswith((".", ",", ";")):
            parts.append(n)
            last += 1
    theirs = next((k for k, n in enumerate(parts) if _WIPO_THEIRS.match(lines[n])), None)
    if theirs is None or theirs + 1 >= len(parts):
        return [UNMARKED, *lines]
    a, b = parts[theirs], parts[theirs + 1]
    out = [*lines[:a], BELOW, *lines[a:b], OWN]
    for line in lines[b:]:
        if len(line) < 80 and re.match(r"(?:partial(?:ly)? )?(?:dissent(?:ing opinion)?|concurring opinion|separate opinion|opinion dissidente|voto particular)\b", line, re.I):
            out.append(SEPARATE)
        out.append(line)
    return out


def _wipo_read(number: str) -> Decision:
    status, page, _ = _wipo_get(f"search/case.jsp?case={number}")
    told = " ".join(page.doc.text_content().split()) if page.doc is not None else ""
    if status == 200 and "The case you requested does not exist" in told:
        die(f"WIPO has no case {number}. Cases of other providers, such as the Forum or the Czech Arbitration Court, are not there", EXIT_NOT_FOUND, tool=TOOL)
    cells = [[" ".join(td.text_content().split()) for td in tr.xpath("./td")] for tr in page.doc.xpath("//tr")] if page.doc is not None else []
    head = {c[0]: c[1] for c in cells if len(c) == 2}
    if status != 200 or head.get("WIPO Case Number", "").upper() != number:
        die(f"the site of WIPO answered HTTP {status} without the details of the case, which says nothing about the decision: {page.url}", EXIT_UPSTREAM, tool=TOOL)
    result = head.get("Decision", "")
    day = next(iter(_us_days(head.get("Decision Date", ""))), "")
    if not day:
        die(f"WIPO names no day of a decision in the case {number} ({result or 'no result told'}). It can be open still, or have ended without a decision: {page.url}", EXIT_NOT_FOUND, tool=TOOL)
    status, text_page, headers = _wipo_get(f"search/text.jsp?case={number}")
    pdf = text_page.body.startswith(b"%PDF")
    if status != 200 or not pdf and text_page.doc is None:
        die(f"the site of WIPO answered HTTP {status} without the text of {number}, though it names a decision of {day}: {page.url}", EXIT_UPSTREAM, tool=TOOL)
    cuts = Cuts()
    if pdf:
        lines = [x for line in cuts.plain(_law.pdf_text(text_page.body)).replace("\f", "\n").splitlines() if (x := " ".join(line.split())) and not re.fullmatch(r"page \d{1,3}", x)]
    else:
        lines = lines_of(text_page.doc.xpath("//body")[0])
        lines = lines[1:] if lines[:1] == [IMAGE] else lines  # the sign of WIPO
    text = " ".join(lines)
    if _joined(number) not in _joined(" ".join(lines[:40])):
        _absent(WIPO_COURT, number, text_page.url, "its first lines do not name the case")
    in_text = day in _us_days(text) or day in day_in(text)
    if not in_text:
        info(f"WARNING: the day {day} stands in the details of the case, and could not be read in the text of the decision", tool=TOOL)
    marked = _wipo_speakers(lines)
    if UNMARKED in marked:
        info("WARNING: Fazan cannot tell in this decision where the panel itself begins to speak: see whose words you quote", tool=TOOL)
    info("this is the decision of a panel under the rules for domain names, and of no court. It binds no other panel, and a court can decide the same dispute anew", tool=TOOL)
    names = head.get("Domain name(s)", "")
    return Decision(
        number, day, "panel decision on a domain name, not of a court", [f"## WIPO panel, Case No. {number}: {names[:200]}", *map(cuts.shown, marked)], text_page, f"{WIPO}search/text.jsp?case={number}", ".pdf" if pdf else ".html",
        {
            "court": "WIPO administrative panel", "file_numbers": number, "parties": f"{head.get('Complainant', '')} v. {head.get('Respondent', '')}"[:300], "domain_names": names[:500], "outcome": result, "panel": head.get("Panelist"),
            "jurisdiction": "international", "language": "see the text", "day_read_in": "text" if in_text else "details of the case", "separate_opinions": marked.count(SEPARATE),
        },
    )


def _wipo_search(q: Query) -> Found:
    if q.first or q.last:
        die("the search of WIPO takes no days: leave out --from and --to, and look at the day of each result", EXIT_USAGE, tool=TOOL)
    status, page, _ = _wipo_get(f"search/fulltext_decisions.jsp?{urlencode({'q': q.words, 'rows': q.limit})}")
    told = " ".join(page.doc.text_content().split()) if page.doc is not None else ""
    if status != 200 or "Full Text Search on WIPO Panel Decisions" not in told:
        _unread(WIPO_COURT, page.url, f"HTTP {status}")
    count = re.search(r"Found ([\d,]+) document", told)
    if count and count[1] == "0":
        return Found([], 0, "")
    rows = []
    for box in page.doc.xpath('//div[@class="listing"]'):  # type: ignore[union-attr]
        title = " ".join(box.xpath("string(.//h3)").split())
        number, day = re.search(rf"\bDecision ({WIPO_NUMBER})(?: for (.+?))?(?: \(\d+ [KM]B\))?$", title, re.I), re.search(r"\b\d{4}-\d\d-\d\d\b", box.xpath('string(.//p[contains(@class, "secondary")])'))
        if not number or not day:
            _unread(WIPO_COURT, page.url, "a row without its number or day")
        rows.append({"id": number[1].upper(), "decision_date": day[0], "title": (number[2] or "")[:200], "citation_url": f"{WIPO}search/text.jsp?case={number[1].upper()}", "ask": number[1].upper()})  # type: ignore[index]
    total = int(count[1].replace(",", "")) if count else 0
    if not rows or total < len(rows):
        _unread(WIPO_COURT, page.url, f"{total or 'no'} results, {len(rows)} rows")
    return Found(rows[: q.limit], total, "those that fit best first")


# ---------------- New York ----------------

NY = "https://www.nycourts.gov/reporter/3dseries/"
NY_COURT = "New York State Law Reporting Bureau"
NY_NUMBER = r"20\d\d N\.? ?Y\.? ?SLIP ?OP\.? ?\d{5}(?: ?\(U\))?"
NY_ADDRESS = r"//(?:www\.)?(?:nycourts\.gov|courts\.state\.ny\.us)/reporter/3dseries/20\d\d/(20\d\d_\d{5})\.htm"
_NY_PAGE = re.compile(r"\s*(?:\{\*\*[^{}]{1,40}\}|\[\*\d{1,3}\])\s*")  # where a page of the printed reports or of the slip opinion begins
_NY_JUDGE = re.compile(r"(?:(?:Chief |Presiding |Acting )*(?:Judge|Justice) )?[A-Z][\w.'’ -]{1,40}(?:, (?:Ch\. ?|P\. ?|A\. ?|S\. ?)*J\.?(?:P\.|S\.C\.|C\.C\.)?)? ?\((?P<how>[^()]*\b(?:dissenting|concurring)\b[^()]*)\)\W", re.I)
_NY_VOTE = re.compile(  # how the judges voted, in the words of the reporter: it names them, and nobody says "I" in it
    r"(?!.*\b(?:I|my|me|majority|would)\b)(?:Concur\W|All concur\b|(?:(?:Chief|Presiding|Associate|Acting) )*(?:Judge|Justice)s? [A-Z]|[A-Z][\w.'’-]*(?:,? (?:and )?[A-Z][\w.'’-]*)*, JJ?\.).{0,380}(?:\bconcurs?\b|\bdissents? (?:in|and)\b|JJ\.)"
)
_NY_NOTES = "## Speaker not marked: notes of the court or of a separate opinion (heading added by Fazan)"


def _ny_parse(asked: str) -> tuple[str, str] | None:
    if m := re.search(NY_ADDRESS, asked, re.I) or re.fullmatch(r"(20\d\d_\d{5})", asked):
        year, _, number = m[1].partition("_")
        return year, number
    m = re.fullmatch(rf"(?:.{{1,120}}?,? )?({NY_NUMBER})", asked, re.I)
    found = re.findall(r"\d+", m[1]) if m else []
    return (found[0], found[1]) if found else None


def _ny_read(ref: tuple[str, str]) -> Decision:
    year, number = ref
    asked, url = f"{year} NY Slip Op {number}", f"{NY}{year}/{year}_{number}.htm"
    status, body, headers, final = cached_get(url, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    doc = _law._html_doc(body, headers) if status in (200, 404) and body.strip() else None
    title = " ".join(doc.xpath("string(//title)").split()) if doc is not None else ""
    if status == 404 or title.startswith("404 ERROR"):  # the site answers HTTP 200 for a page it does not have
        die(
            f"the site of the {NY_COURT} has no page for {asked}. It begins at the end of 2003, and holds many decisions of trial courts, those numbered 30000 to 39999, only as a PDF elsewhere, "
            "so this does not show that there is none", EXIT_NOT_FOUND, tool=TOOL,
        )
    if status != 200 or doc is None or not re.search(r"NY ?Slip ?Op", title):
        die(f"the site of the {NY_COURT} answered HTTP {status} without a decision, which says nothing about {asked}. When it shows a check for people, the user can open the page: {url}", EXIT_UPSTREAM, tool=TOOL)
    lines = [x for line in lines_of(doc.xpath("//body")[0]) if (x := _NY_PAGE.sub(" ", line).strip())]
    head = " ".join(lines[:10])
    named = re.search(rf"\b{year} NY ?Slip ?Op ?{number}(\(U\))?", head)
    if not named:
        _absent(NY_COURT, asked, url, f"it is headed {title[:100]}")
    day = next((d for line in lines[:10] if re.fullmatch(r"(?:Decided on )?[A-Z][a-z]+ \d{1,2}, \d{4}", line) for d in _us_days(line)), "")
    if not day:
        _absent(NY_COURT, asked, url, "its heading gives no day")
    court = next((line for line in lines[1:10] if re.match(r"(?:Court of Appeals|Appellate (?:Division|Term)|(?:Supreme|Surrogate|County|Family|City|Civil|Criminal|District|Justice|Town|Village)\w*(?:['’]s)? Court|Court of Claims)\b", line)), "")
    if not court:
        _absent(NY_COURT, asked, url, "its heading names no court")
    out: list[str] = []
    apart = False
    for n, line in enumerate(lines):
        if n > 10 and (_NY_JUDGE.match(line) or re.match(r".{0,120}\bwho (?:dissents?|concurs?)\b.{0,60}\b(?:memorandum|opinion)\b", line)):
            out.append(SEPARATE)
            apart = True
        elif line == "Footnotes" and SEPARATE in out:  # the notes of all the opinions stand together at the end
            out.append(_NY_NOTES)
            apart = False
        elif apart and len(line) < 400 and _NY_VOTE.match(line):
            out.append(OWN)
            apart = False
        out.append(line)
    text = " ".join(lines)
    if SEPARATE not in out and re.search(r"\bdissents?\b(?:(?! from the)).{0,60}\b(?:opinion|memorandum)\b|\((?:dissenting|concurring)", text):
        info("WARNING: the text speaks of a dissent or a concurring opinion, and Fazan did not find where it begins: see whose words you quote", tool=TOOL)
    votes = len(re.findall(r"\b(?:Judge|Justice|J\.) [\w.'’-]*,? ?(?:concurs|dissents)\b[^.]{0,80}?\bin an? (?:\w+ ){0,3}(?:opinion|memorandum)\b", text))
    if out.count(SEPARATE) and votes > out.count(SEPARATE):
        info(f"WARNING: by the votes at the end single judges wrote {votes} opinions, and Fazan found where {out.count(SEPARATE)} of them begin: see whose words you quote", tool=TOOL)
    if _NY_NOTES in out:
        info("the notes at the end belong to the court or to a separate opinion: look for the number of the note in the text to see whose it is", tool=TOOL)
    printed = re.search(rf"{number}(?:\(U\))? ?\[([^\]]+)\]", head)
    state = next((line for line in lines[:12] if re.match(r"This opinion is uncorrected", line)), "") or next((line for line in lines[:12] if line.startswith("As corrected through")), "")
    if "uncorrected" in state:
        info(f"WARNING: the page says: {state}", tool=TOOL)
    info("the marks for the pages of the printed reports are left out of the text: for a pin cite, look at the page", tool=TOOL)
    citation = f"{asked}{'(U)' if named[1] else ''}"  # type: ignore[index]
    return Decision(
        citation, day, "decision", [f"## New York, {court}: {title}", *out], Page(body, headers[RETRIEVED_AT], final), url,
        fields={"court": f"{court} (New York)", "parties": title.partition(" (20")[0], "reported_as": printed[1] if printed else None, "state_of_text": state or None, "separate_opinions": out.count(SEPARATE)},
    )


def _ny_search(q: Query) -> Found:
    die("the search of the New York reports asks for a check that only a person can pass, so Fazan does not search there: ask the user to search at https://www.nycourts.gov/reporter/, and read the decision here by its number, such as 2020 NY Slip Op 00999", EXIT_USAGE, tool=TOOL)


# ---------------- Japan ----------------

JP = "https://www.courts.go.jp/hanrei/"
JP_COURT = "Supreme Court of Japan"
JP_NUMBER = r"(?:昭和|平成|令和) ?(?:元|\d{1,2}) ?年? ?[(（][^()（）\d\s]{1,3}[)）] ?第? ?\d{1,5} ?号?"
JP_ADDRESS = r"//(?:www\.)?courts\.go\.jp/(?:hanrei/\d+/detail2\b|app/hanrei_jp/detail2\?id=\d+|assets/hanrei/hanrei-pdf-\d+\.pdf)"
JP_NOTE = note("courts.go.jp")
# How the form of the site names the marks of the cases that reach the Supreme Court.
_JP_MARKS = {
    "あ": 1, "き": 4, "さ": 7, "し": 8, "す": 9, "せ": 10, "そ": 11, "つ": 13, "ね": 15, "ひ": 18, "み": 21, "め": 23, "も": 24, "ゆ": 26, "れ": 28, "を": 31, "ア": 33, "オ": 35, "ク": 37, "テ": 43, "ネ": 46,
    "マ": 53, "ム": 55, "モ": 56, "ヤ": 58, "ヨ": 59, "ラ": 60, "レ": 63, "ワ": 64, "医へ": 67, "許": 71, "行ウ": 76, "行ケ": 79, "行コ": 80, "行ス": 82, "行ツ": 86, "行テ": 87, "行ト": 88, "行ナ": 89, "行ニ": 90, "行ヒ": 91,
    "行フ": 92, "受": 94, "上告": 100, "選": 105, "秩ち": 106, "分": 109, "分ク": 110,
}
_JP_ERAS = (("令和", "20190501"), ("平成", "19890108"), ("昭和", "19261225"))
_JP_CASE = re.compile(r"(昭和|平成|令和)(元|\d{1,2})年?\(([^()\d]{1,3})\)第?(\d{1,5})号?")
_JP_ITEM = re.compile(r"第?[０-９\d]{1,2}|[一二三四五六七八九十]{1,3}|[(（][０-９\d一二三四五六七八九十ア-ン]{1,3}[)）]|[ア-ン]|[①-⑳]")  # the number of a paragraph, on a line of its own
_JP_JUDGE = re.compile(r"(?:(?<=。)|^)(?=裁判官[^。「」]{1,120}?の[^。「」の]{0,4}意見(?:の要旨)?は[、，]?(?:次|左|以下)の(?:とおり|通り))")
_JP_BELOW = re.compile(r"(?:\S{1,5} )?(?:原審|原々審|第[１1一]審)は[、，][^。]*(?:した|している|する|いう|である)。|(?:\S{1,5} )?(?:論旨|所論)は[、，][^。]*(?:いう|主張する|いうもの|いうの)(?:である)?。")
_JP_TURN = re.compile(r"(?<=。)(?=しかし|しかるに|もっとも|けれども|そうすると|そこで|よって|したがって|(?:論旨|所論)は[、，]?(?:いずれも)?(?:採用|理由))")
_JP_LIST = re.compile(r"[^。]*(?:次|以下|左)の(?:とおり|通り|ように)")
_JP_SECTION = re.compile(r"(?:(?P<figure>第?[０-９\d]{1,2}|[一二三四五六七八九十]{1,3})|(?P<brackets>[(（][^()（）]{1,3}[)）])|(?P<kana>[ア-ン])|(?P<circle>[①-⑳])) ")
_JP_ANSWER = re.compile(r"(?:\S{1,5} )?(?:しかし|しかるに|けれども)[^。]*(?:原審|原判決|(?:上記|右|前記|以上)の?(?:認定)?判断)|(?:\S{1,5} )?(?:原審の|原判決の)?(?:上記|右|前記|以上の?)(?:認定)?判断は")


def _jp_plain(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def _jp_case(text: str) -> tuple[str, str, str, str] | None:
    """Era, year, mark and number of a case: 平成２４年（受）第２２８０号 and 平成24(受)2280 are the same."""
    m = _JP_CASE.search(_jp_plain(text))
    return (m[1], "1" if m[2] == "元" else str(int(m[2])), m[3], str(int(m[4]))) if m else None


def _jp_parse(asked: str) -> tuple[str, Any] | None:
    if re.search(JP_ADDRESS, asked, re.I):
        return "page", re.findall(r"(?:hanrei/|id=|pdf-)(\d+)", asked)[-1]
    case = _jp_case(asked) if re.fullmatch(rf"(?:.{{0,40}}? )?{JP_NUMBER}", " ".join(asked.split())) else None
    return ("case", case) if case else None


def _jp_get(path: str) -> Page:
    status, body, headers, final = cached_get(JP + path, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    if status == 404:
        die(f"the site of the {JP_COURT} has no page {JP}{path}, which does not show that there is no such decision", EXIT_NOT_FOUND, tool=TOOL)
    doc = _law._html_doc(body, headers) if status == 200 and body.strip() else None
    if doc is None:
        die(f"the site of the {JP_COURT} answered HTTP {status} without a page, which says nothing about its decisions: {JP}{path}", EXIT_UPSTREAM, tool=TOOL)
    return Page(body, headers[RETRIEVED_AT], final, doc)


def _jp_iso(text: str) -> str:
    """平成25年4月9日 as 2013-04-09."""
    m = re.search(r"(昭和|平成|令和)(元|\d{1,2})年(\d{1,2})月(\d{1,2})日", _jp_plain(text))
    return f"{int(dict(_JP_ERAS)[m[1]][:4]) - 1 + (1 if m[2] == '元' else int(m[2])):04d}-{int(m[3]):02d}-{int(m[4]):02d}" if m else ""


def _jp_day(side: str, day: str) -> dict[str, str]:
    era, start = next((e for e in _JP_ERAS if day >= e[1]), _JP_ERAS[-1])
    return {f"filter[judge{part}{side}]": value for part, value in (("Gengo", era), ("Year", str(int(day[:4]) - int(start[:4]) + 1)), ("Month", str(int(day[4:6]))), ("Day", str(int(day[6:]))))}


def _jp_rows(options: dict[str, str]) -> tuple[list[dict[str, str]], int]:
    page = _jp_get("search2/index.html?" + urlencode({"courtCaseType": "1", **options}))
    said = [" ".join(t.split()) for t in page.doc.xpath("//text()[not(ancestor::script)]")]  # type: ignore[union-attr]
    if "該当する裁判例がありませんでした。" in said:
        return [], 0
    count = next((int(m[1].replace(",", "")) for t in said if (m := re.match(r"([\d,]+)件中 [\d,]+～[\d,]+件を表示", t))), 0)
    rows = []
    for row in page.doc.xpath('//tr[.//a[contains(@href, "/detail2/")]]'):  # type: ignore[union-attr]
        told = [" ".join(p.text_content().split()) for p in row.xpath(".//td//p")]
        number, name = (told[0].split(" ", 1) + [""])[:2] if told else ("", "")
        day, which = _jp_iso(told[1]) if len(told) > 1 else "", re.search(r"(\d+)/detail2/", row.xpath('string(.//a[contains(@href, "/detail2/")]/@href)'))
        if not _jp_case(number) or not day or not which:
            _unread(JP_COURT, page.url, "a row without its number or day")
        rows.append({"id": number, "decision_date": day, "title": f"{name}: {told[1].partition(' ')[2]}"[:200], "citation_url": f"{JP}{which[1]}/detail2/index.html", "ask": number})  # type: ignore[index]
    if not rows or count < len(rows):
        _unread(JP_COURT, page.url, f"{count or 'no'} results, {len(rows)} rows")
    return rows, count


def _jp_paragraphs(text: str) -> list[str]:
    """The text of the PDF, which breaks each line where the page ends, put together again. A line that may go on is joined: words that stand together stay together."""
    def width(line: str) -> float:
        return sum(1 if unicodedata.east_asian_width(c) in "WFA" else 0.5 for c in line)

    out: list[str] = []
    before = ""  # the line above, as it was printed
    for line in (re.sub(r"(?<=[ぁ-ヿ一-鿿々、。]) (?=[ぁ-ヿ一-鿿々])", "", x.strip()) for x in text.replace("\f", "\n").splitlines()):
        if not line or re.fullmatch(r"[-－―] ?[\d０-９]{1,3} ?[-－―]", line):
            continue
        if re.fullmatch("[ぁ-ん]{1,6}", line) and width(before) >= 27 and not before.endswith("。"):
            continue  # how a rare character is read, printed small above it: the end of a sentence has its 。
        if line == "文" and before == "主" or line == "由" and before == "理":
            out[-1] += line
        elif before and _JP_ITEM.fullmatch(before):
            out[-1] += f" {line}"
        elif before and not before.endswith(("。", "）", "」")) and re.match("[ぁ-ん]", line):
            out[-1] += line
        elif before and width(before) >= (35 if before.endswith("。") else 27) and not (_JP_ITEM.fullmatch(line) and before.endswith("。")):
            out[-1] += line
            if _JP_ITEM.fullmatch(line):  # a number inside a sentence, as in 前記２(1)のとおり: the next line goes on with it
                line = before
        else:
            out.append(line)
        before = line
    return out


def _jp_speakers(lines: list[str]) -> list[str]:
    """Headings above the opinions of single judges, and above what the court tells of the court below and of the appeal."""
    out: list[str] = []
    apart = below = listed = False
    level = ""

    def step(part: str) -> str:
        return m.lastgroup or "" if (m := _JP_SECTION.match(part)) else ""

    for paragraph in (part for line in lines for part in _JP_JUDGE.split(line) if part):
        if _JP_JUDGE.match(paragraph):
            out.append(SEPARATE)
            apart = True
        if apart:
            out.append(paragraph)
            continue
        for part in _JP_TURN.split(paragraph):
            if _JP_BELOW.match(part):
                out += [] if below else [BELOW]
                below = True
                out.append(part)
                listed, level = bool(_JP_LIST.match(part)), step(part)
                continue
            # What follows "judged as follows" is all of the court below, until the next section of the same rank or the answer of the court.
            if below and not (listed and not _JP_ANSWER.match(part) and step(part) not in {"figure", level} - {""}):
                out.append(OWN)
                below = False
            out.append(part)
    return out


def _jp_read(ref: tuple[str, Any]) -> Decision:
    kind, which = ref
    if kind == "case":
        era, year, mark, number = which
        asked = f"{era}{year}({mark}){number}"
        if mark not in _JP_MARKS:
            die(f"({mark}) is no mark of a case at the {JP_COURT}: Fazan reads only its decisions, such as 平成24(受)2280, and none of the lower courts", EXIT_USAGE, tool=TOOL)
        rows, _ = _jp_rows({"filter[jikenGengo]": era, "filter[jikenYear]": year, "filter[jikenCode]": str(_JP_MARKS[mark]), "filter[jikenNumber]": number})
        rows = [r for r in rows if _jp_case(r["id"]) == which]
        if not rows:
            die(f"the site of the {JP_COURT} shows no decision {asked}. It does not hold all decisions, and none of the lower courts is looked for here, so this does not show that there is none", EXIT_NOT_FOUND, tool=TOOL)
        if len(rows) > 1:
            _several(JP_COURT, asked, [(r["citation_url"], f"{r['decision_date']}, {r['title'][:80]}") for r in rows])
        which = rows[0]["citation_url"].split("/")[-3]
    else:
        asked = f"with the page {which}"
    page = _jp_get(f"{which}/detail2/index.html")
    url = f"{JP}{which}/detail2/index.html"
    told = {str(m.get("name")): " ".join(str(m.get("content")).split()) for m in page.doc.xpath("//meta[@name and @content]")}  # type: ignore[union-attr]
    shown = {" ".join(d.xpath("string(./dt)").split()): " ".join(d.xpath("string(./dd)").split()) for d in page.doc.xpath("//dl[dt and dd]")}  # type: ignore[union-attr]
    case, day, court = _jp_case(told.get("composite_jiken_number", "")), _jp_iso(told.get("judge_date_wareki", "")), told.get("court_name", "")
    if not court.startswith("最高裁判所"):
        _absent(JP_COURT, asked, url, "the page names no bench of the Supreme Court")
    if not case or kind == "case" and case != ref[1]:
        _absent(JP_COURT, asked, url, f"it is headed {told.get('composite_jiken_number') or 'without a number'}")
    if not day or told.get("judge_date", "")[:10] != day:
        _absent(JP_COURT, asked, url, "the page gives no clear day")
    if not told.get("pdf_url", "").endswith(f"/hanrei-pdf-{which}.pdf"):
        _absent(JP_COURT, asked, url, "the page links no text of this decision")
    status, body, headers, final = cached_get(f"https://www.courts.go.jp/assets/hanrei/hanrei-pdf-{which}.pdf", timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    lines = _jp_paragraphs((cuts := Cuts()).plain(_law.pdf_text(body))) if status == 200 and body.startswith(b"%PDF") else []
    if sum(map(len, lines)) < 80:
        die(f"the site of the {JP_COURT} gave no text for this decision (HTTP {status}); the user can open the page: {url}", EXIT_UPSTREAM, tool=TOOL)
    # The newer texts open with the number and the day; the older ones begin with the order.
    head = _jp_plain("".join(lines[:6]))
    if (named := re.findall(_JP_CASE, head)) and case not in {_jp_case(f"{e}{y}({m}){n}") for e, y, m, n in named}:
        _absent(JP_COURT, asked, url, "its text carries another number")
    # The PDF mixes the order of the names at the end.
    signed = next((n for n in range(len(lines) - 1, 5, -1) if re.match(r"[(（]?裁判長裁判官", lines[n])), len(lines))
    names = " ".join(lines[signed:])
    out = _jp_speakers(lines[:signed])
    if SEPARATE not in out and re.search(r"の(?:各)?(?:反対|補足|少数)?意見がある|(?:反対|補足)意見は", "".join(lines)):
        info("WARNING: the text speaks of an opinion of a single judge, and Fazan did not find where it begins: see whose words you quote", tool=TOOL)
    if BELOW in out:
        info(f"what stands under \"{BELOW[3:]}\" is what the court tells of the judgment below or of the appeal. Fazan knows such places by their first words and can miss some: look for 原審, 論旨 and 所論", tool=TOOL)
    info("the site puts letters such as Ａ for names and says that its text may differ from the original. Fazan leaves out the small readings above rare characters", tool=TOOL)
    notes = [f"{JP_NOTE}{label}: {shown[label]}" for label in ("判示事項", "裁判要旨", "参照法条") if shown.get(label)] + ([f"{JP_NOTE}the judges, in the order in which the PDF gives them: {names}"] if names else [])
    number = told["composite_jiken_number"]
    return Decision(
        number, day, told.get("judge_type_name", ""), [f"## {court}, {number}, {told.get('jiken_name', '')}", *map(cuts.shown, out), *notes], Page(body, headers[RETRIEVED_AT], final), url, ".pdf",
        fields={"court": f"{court} ({JP_COURT})", "case_name": told.get("jiken_name") or None, "outcome": told.get("judge_result_name") or None, "reported_as": shown.get("判例集等巻・号・頁") or None, "separate_opinions": out.count(SEPARATE)},
        file=f"{day}_{which}",
    )


def _jp_search(q: Query) -> Found:
    words = [w.strip('"') for w in re.findall(r'"[^"]+"|\S+', q.words)]
    if not 1 <= len(words) <= 2:
        die("the search of the Supreme Court of Japan takes one word or two, in Japanese, such as 借家権 看板", EXIT_USAGE, tool=TOOL)
    options = {"query1": words[0], "query2": words[1] if len(words) > 1 else ""}
    if q.first or q.last:
        options |= {"filter[judgeDateMode]": "2", **_jp_day("From", max(q.first or "0", "19470803")), **_jp_day("To", q.last or f"{datetime.now(timezone.utc):%Y%m%d}")}
    rows, total = _jp_rows(options)
    if any(q.first and r["decision_date"].replace("-", "") < q.first or q.last and r["decision_date"].replace("-", "") > q.last for r in rows):
        _unread(JP_COURT, JP, "decisions of other days than those asked for")
    return Found(rows[: q.limit], total, "the newest first", "the first 30 at most")


COURTS = {
    "se": Court(
        "Sveriges Domstolar (Sweden)", "Swedish", "not said: open data of the courts",
        "Sveriges Domstolar, öppna data (https://www.domstol.se)", "Open data of the courts: free to use, also in services", "NJA 2020 s. 397", _se_parse, _se_read, _se_search,
        "all the words are in the decision, and other forms of a word can count too; one phrase stands in quotes",
    ),
    "hk": Court(
        "Judiciary of Hong Kong", "English", "not said: published by the Judiciary",
        "Judiciary of the Hong Kong SAR, Legal Reference System (https://legalref.judiciary.hk)", "For private study and research; ask the Judiciary before you use judgments commercially", HK_EXAMPLE, _hk_parse, _hk_read, _hk_search,
        "one phrase in quotes is found as it stands; of words without quotes, one is enough, in any of its forms",
    ),
    "ee": Court(
        "Riigikohus (Estonia)", "Estonian", "not said: published by the court",
        "Riigikohus (https://www.riigikohus.ee)", "No terms found; court decisions are free of copyright in Estonia", "3-2-1-25-10", _ee_parse, _ee_read, _ee_search,
        "the words stand in the ruling in this order, one after the other, as in a phrase: search with one word or two",
    ),
    "cz": Court(
        "Nejvyšší soud (Czechia)", "Czech", "not said: published by the court",
        "Nejvyšší soud (https://www.nsoud.cz)", "No terms found; official works are free of copyright in Czechia", "25 Cdo 1017/2004", _cz_parse, _cz_read, _cz_search,
        "all the words are in the decision; write papouš* for other endings. A phrase stands in quotes",
    ),
    "cz-admin": Court(
        "Nejvyšší správní soud (Czechia)", "Czech", "not said: published by the court",
        "Nejvyšší správní soud (https://www.nssoud.cz)", "No terms found; official works are free of copyright in Czechia", "5 As 194/2014 - 45", _nss_parse, _nss_read, _nss_search,
        "the words are in the decision, and other forms of a word count too",
    ),
    "us-bia": Court(
        "Board of Immigration Appeals and Attorney General (United States)", "English", "not said: published by the US Justice Department",
        "US Department of Justice, Executive Office for Immigration Review (https://www.justice.gov/eoir)", "A work of the US government: free to use", "24 I&N Dec. 824", _bia_parse, _bia_read, _bia_search,
        "the words are in the name or in the summary that the list of the Justice Department gives, not in the decision itself",
    ),
    "be": Court(
        "Juportal (Belgium)", "Dutch, French or German", "not said: published by the courts and the Belgian justice ministry",
        "Juportal, FPS Justice, Belgium (https://juportal.be)", "Decisions are free of copyright in Belgium", "ECLI:BE:CASS:2020:ARR.20200109.1N.1", _be_parse, _be_read, _be_search,
        "no search here, only reading by ECLI, or by number for the Constitutional Court (1/2024): the site asks for a person before it searches",
    ),
    "wipo": Court(
        "WIPO domain name panels (UDRP)", "English, or that of the case", "not said: published by WIPO",
        "WIPO Arbitration and Mediation Center (https://www.wipo.int/amc/en/domains/)", "CC BY 4.0 unless a text says otherwise: name WIPO, and say what you changed", "D2000-0003", _wipo_parse, _wipo_read, _wipo_search,
        "the words are in the decision, and other forms of a word can count too; a phrase stands in quotes",
    ),
    "us-ny": Court(
        "Courts of the State of New York", "English", "not said: published by the State Reporter; the printed Official Reports count",
        "New York State Law Reporting Bureau (https://www.nycourts.gov/reporter/)", "Published under section 431 of the Judiciary Law; no terms of reuse found", "2020 NY Slip Op 00999", _ny_parse, _ny_read, _ny_search,
        "no search here, only reading by slip opinion number: the site asks for a person before it searches",
    ),
    **us_state_courts.COURTS,
    **ie_courts.COURTS,
    "jp": Court(
        "Supreme Court of Japan", "Japanese", "not said: published by the court, with names replaced",
        "Courts in Japan (https://www.courts.go.jp/hanrei/)", "Judgments are free of copyright in Japan; the site asks that its content is not changed", "平成24(受)2280", _jp_parse, _jp_read, _jp_search,
        "one word or two, in Japanese, and both are in the decision",
    ),
}


def add_parser(top: Any) -> None:
    register(top, "courts", "", COURTS, "Decisions of courts and tribunals", {"days": " (not for hk, cz-admin, us-bia, be, wipo, us-ny, us-sd and us-me)", "limit": "; hk shows 10 at most, us-sd 20, ie 20, ee 25, jp 30, cz-admin 40"})
