"""Decisions of the two supreme courts of Czechia, each from its own site: `fazan law courts search|text cz ...` and `cz-admin`.

The Constitutional Court stands in `const_courts`.
"""
from __future__ import annotations

import re
from urllib.parse import quote, urlencode

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, RETRIEVED_AT, cached_get, die, info
from fazan.const_courts import IMAGE, SEPARATE, TOOL, Court, Decision, Found, Page, Query, _absent, _day_first, _joined, _parts, _several, _unread, day_in, lines_of
from fazan.passages import note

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
NSS_SHOWN = 40  # results on a page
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
    """One page of results. asked: the technical name of a field of the search form, and what to write there."""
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
    if len(rows) != min(total, NSS_SHOWN):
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
    rows, total = _nss_find({"textDokumentu": q.words})
    return Found(
        [{"id": r["name"], "decision_date": r["day"], "title": ", ".join(filter(None, (r["form"], r["result"]))), "court_of": r["court"], "citation_url": f"{NSS}DokumentDetail/Index/{r['page']}", "ask": f"ID={r['page']}"} for r in rows[: q.limit]],
        total, "the newest first", f"the first {NSS_SHOWN} at most; the regional courts are in the list too, and senat NSS stands for the Supreme Administrative Court",
    )


COURTS = {
    "cz": Court(
        "Nejvyšší soud (Czechia)", "Czech", "not said: published by the court",
        "Nejvyšší soud (https://www.nsoud.cz)", "No terms found; official works are free of copyright in Czechia", "25 Cdo 1017/2004", _cz_parse, _cz_read, _cz_search,
        "all the words are in the decision; write papouš* for other endings. A phrase stands in quotes",
    ),
    "cz-admin": Court(
        "Nejvyšší správní soud (Czechia)", "Czech", "not said: published by the court",
        "Nejvyšší správní soud (https://www.nssoud.cz)", "No terms found; official works are free of copyright in Czechia", "5 As 194/2014 - 45", _nss_parse, _nss_read, _nss_search,
        "the words are in the decision, and other forms of a word count too",
        undated=f"the search of the {NSS_COURT} is not asked by days here: leave out --from and --to, and look at the day of each result", most=NSS_SHOWN,
    ),
}
