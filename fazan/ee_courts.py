"""Rulings of the Supreme Court of Estonia, from its own site: `fazan law courts search|text ee ...`."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlencode

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info
from fazan.const_courts import SEPARATE, TOOL, Court, Decision, Found, Page, Query, _absent, _day_first, _several, _unread, day_in, lines_of

EE = "https://rikos.rik.ee/"
EE_COURT = "Supreme Court of Estonia"
EE_SHOWN = 25  # results asked for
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
    if not count or not rows and count[1] != "0" or count[1] == "0" and "ei andud tulemusi" not in told or len(rows) != min(int(count[1]), EE_SHOWN):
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
        "tekst": q.words.replace('"', ""), "otsuseKpalgus": _day_first(q.first, "."), "otsuseKpLopp": _day_first(q.last, "."), "pageSize": EE_SHOWN, "kuvadaVaartus": "Pealkiri", "sortVaartus": "LahendiKuulutamiseAeg", "sortAsc": "false",
    })
    rows, total = _ee_rows(page)
    if any(q.first and r["decision_date"].replace("-", "") < q.first or q.last and r["decision_date"].replace("-", "") > q.last for r in rows):
        _unread(EE_COURT, page.url, "decisions of other days than those asked for")
    return Found(rows[: q.limit], total, "the newest first", f"the first {EE_SHOWN} at most")


COURTS = {
    "ee": Court(
        "Riigikohus (Estonia)", "Estonian", "not said: published by the court",
        "Riigikohus (https://www.riigikohus.ee)", "No terms found; court decisions are free of copyright in Estonia", "3-2-1-25-10", _ee_parse, _ee_read, _ee_search,
        "the words stand in the ruling in this order, one after the other, as in a phrase: search with one word or two",
        most=EE_SHOWN,
    ),
}
