"""Decisions of the International Court of Justice: `fazan law icj list 178` and `fazan law icj add FILE URL`.

The pages of the cases are open to programs. The PDFs stand behind a check for people, so Fazan does not download them: `list` names them, the user
saves one in a browser, and `add` files it. The opinion of a single judge has the same kind of address as the decision, so the page of the case, and
not the user, says which of the two a file is.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any
import unicodedata

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, cached_get, die, emit, info, now_iso, safe_filename

TOOL = "law"
COURT = "International Court of Justice"
SITE = "https://www.icj-cij.org"
ADDRESS = r"//(?:www\.)?icj-cij\.org/(?:index\.php/)?case/(\d{1,4})(?!\d)"
FILE = r"https://www\.icj-cij\.org/sites/default/files/case-related/(\d{1,4})/([\w.-]+)\.pdf"
# Page of a case: (how a decision on it begins, what `type` says). An advisory opinion binds nobody.
PAGES = {"judgments": ("Judgment", "Judgment"), "orders": ("Order", "Order"), "advisory-opinions": ("Advisory Opinion", "Advisory opinion")}
VIA = ("user", "shared-browser", "t3-browser", "agent-browser")
TERMS = "Not to be reproduced or used for commercial purposes. The printed version is the official one"


@dataclass
class Paper:
    case: int
    name: str  # of the case
    title: str
    kind: str  # Judgment, Order, Advisory opinion, or what a judge added
    day: str
    of: str  # for the opinion of a judge: the decision it belongs to
    files: dict[str, str]  # language: address

    @property
    def page(self) -> str:
        return f"{SITE}/case/{self.case}"


def _flat(text: str) -> str:
    return " ".join(text.split())


def _plain(text: str) -> str:
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return _flat(re.sub(r"[^\w]+", " ", text)).casefold()


def _strange(url: str, why: str) -> None:
    die(f"the site of the {COURT} answered in a form this command does not know ({why}), which says nothing about the case: {url}", EXIT_UPSTREAM, tool=TOOL)


def _files(node: Any, case: int, url: str) -> dict[str, str]:
    out = {}
    for a in node.xpath('./div[contains(@class, "file-buttons")]/a'):
        address = a.get("href") or ""
        m = re.fullmatch(FILE, address)
        if not m or int(m[1]) != case:
            _strange(url, "an address of another place")
        out[_flat(a.text_content())] = address
    if not out:
        _strange(url, "a document without a file")
    return out


def _papers(case: int) -> list[Paper]:
    """All decisions of a case with the opinions of judges beside them."""
    out: list[Paper] = []
    for part, (begins, kind) in PAGES.items():
        url = f"{SITE}/case/{case}/{part}"
        status, body, headers, final = cached_get(url, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
        doc = _law._html_doc(body, headers) if status == 200 and body.strip() else None
        if doc is None:
            more = ". It answers HTTP 500 also for a number that no case has" if status == 500 else ""
            die(f"the site of the {COURT} answered HTTP {status} for the case {case}{more}. The list of cases: {SITE}/list-of-all-cases", EXIT_UPSTREAM, tool=TOOL)
        names = doc.xpath('//h1//span[contains(@class, "field--name-title")]')
        if len(names) != 1 or final != url:
            _strange(url, "no name of a case")
        name = _flat(names[0].text_content())
        for node in doc.xpath('//div[@class="cases-document"]'):
            title = _flat("".join(node.xpath('./div[@class="title-wrapper"]/a[1]//text()')))
            days = _law.dates_in(title)
            if not title.startswith(begins) or len(days) != 1:
                _strange(url, f"a decision called {title[:60]!r}")
            day = _law._iso_date(days[0])
            out.append(Paper(case, name, title, kind, day, "", _files(node, case, url)))
            for sub in node.xpath('.//div[contains(concat(" ", @class, " "), " subdocument ")]'):
                own = _flat("".join(sub.xpath("./a[1]//text()")))
                if not own:
                    _strange(url, "an opinion without a title")
                out.append(Paper(case, name, own, _speaks(own), day, title, _files(sub, case, url)))
        if len(doc.xpath('//a[contains(@href, "/case-related/") and contains(@class, "file-button")]')) != sum(len(p.files) for p in out if p.kind == kind or p.of.startswith(begins)):
            _strange(url, "files that belong to no decision")
    return out


def _speaks(title: str) -> str:
    """What a judge added. Everything that stands under a decision is of a judge, also under a title not known here."""
    low = title.lower()
    return "Dissenting opinion" if "dissent" in low else "Declaration" if "declaration" in low else "Separate opinion"


def _case(asked: str) -> int:
    m = re.search(ADDRESS, asked) or re.fullmatch(r"(?:case )?(\d{1,4})", asked.strip(), re.I)
    if not m or not int(m[1]):
        die(f"{asked!r} is no case of the {COURT}: give its number on the site, such as 178, or its address. The numbers: {SITE}/list-of-all-cases", EXIT_USAGE, tool=TOOL)
    return int(m[1])  # type: ignore[index]


def cmd_list(a: argparse.Namespace) -> None:
    case = _case(a.case)
    day = _law._iso_date(_law._check_date8(a.date, "--date") or "") if a.date else ""
    papers = [p for p in _papers(case) if not day or p.day == day]
    if not papers:
        die(f"the site of the {COURT} names no judgment, order or advisory opinion for the case {case}{f' on {day}' if day else ''}: {SITE}/case/{case}", EXIT_NOT_FOUND, tool=TOOL)
    for p in papers:
        english = p.files.get("English")
        emit({
            "case": p.case, "name": p.name, "title": p.title, "type": p.kind, "by": "one or more judges, not the Court" if p.of else COURT, **({"added_to": p.of} if p.of else {}), "decision_date": p.day, "files": p.files, "citation_url": p.page,
            **({"save": f"fazan law icj add FILE.pdf {english}"} if english else {}),
        })
    info("the PDFs stand behind a check for people. Ask the user to open the one that the question needs, or open it in a browser they can see, and save it. Then `fazan law icj add FILE.pdf ADDRESS`", tool=TOOL)


def _proof(p: Paper, text: str) -> str:
    """Why the text does not show that it is this decision, or ""."""
    head = _plain(text[:10_000])
    if "international court of justice" not in head:
        return "it does not name the Court"
    if p.day.replace("-", "") not in _law.dates_in(text[:10_000]):
        return f"its first pages do not have the day {p.day}"
    if not re.search(rf"\b{p.kind.casefold()}\b", head):
        return f"its first pages do not say that it is a {p.kind.lower()}"
    sides = re.search(r"\(([^()]+(?:\([^()]*\)[^()]*)*)\)\s*$", p.name)
    if sides and " v. " in sides[1]:
        between = _plain(re.split(r": ", sides[1])[0])
        return "" if between in head else f"its first pages do not name the parties as the site does ({sides[1]})"
    words = {w for w in _plain(p.name).split() if len(w) > 4}
    missing = sorted(w for w in words if w not in head.split())
    return f"its first pages do not have these words of the name of the case: {', '.join(missing)}" if missing or not words else ""


def cmd_add(a: argparse.Namespace) -> None:
    if not (m := re.fullmatch(FILE, a.url)):
        die(f"{a.url!r} is not the address of a PDF in a case of the {COURT}: `fazan law icj list CASE` gives it", EXIT_USAGE, tool=TOOL)
    try:
        body = Path(a.file).read_bytes()
    except OSError as exc:
        die(f"cannot read {a.file}: {exc.strerror}", EXIT_USAGE, tool=TOOL)
    if not body.lstrip().startswith(b"%PDF"):
        die(f"{a.file} is no PDF. A saved page of the check for people is no decision", EXIT_USAGE, tool=TOOL)
    found = [(p, lang) for p in _papers(int(m[1])) for lang, address in p.files.items() if address == a.url]  # type: ignore[index]
    if len(found) != 1:
        die(f"the site of the {COURT} names this file {len(found)} times among the decisions of the case {m[1]}, so nothing shows what it is: {SITE}/case/{m[1]}", EXIT_NOT_FOUND, tool=TOOL)  # type: ignore[index]
    p, lang = found[0]
    if lang != "English":
        die(f"this is the file in {lang}. `add` can check only the English one: {p.files.get('English', 'which the site does not have')}", EXIT_USAGE, tool=TOOL)
    text = _law.pdf_text(body, marks=True)
    if len(text) < _law.MIN_TEXT:
        die("the PDF has no readable text (a scan?), so nothing shows that it is the decision, and nothing was saved", EXIT_NOT_FOUND, tool=TOOL)
    if p.of:
        # The paper of a judge mostly names neither the case nor the day.
        judge = _plain(re.split(r"\b(?:Judge(?: ad hoc)?|Vice-President|President)\b", p.title)[-1])
        head = _plain(text[:4000])
        why = "" if judge and judge.split()[-1] in head.split() and p.kind.split()[0].casefold() in head else f"its first page does not name {p.title!r}"
    else:
        why = _proof(p, text)
    if why:
        die(f"the PDF does not show that it is {p.title!r} in the case {p.case} ({why}), so nothing was saved. Is it the file from {a.url}?", EXIT_NOT_FOUND, tool=TOOL)

    fields: dict[str, Any] = {
        "id": f"ICJ {p.case}", "jurisdiction": "international", "official": True, "court": COURT, "title": p.name, "type": p.kind, "file_numbers": str(p.case), "identity": "unconfirmed" if p.of else "confirmed", "version_or_as_of": p.day,
        "decision_date": p.day, "language": lang, "via": a.via, "credit": f"{COURT} ({SITE})", "terms": TERMS,
    }
    if p.of:
        info(f"these are the words of {p.title.partition(' of ')[2] or 'a judge'}, not of the Court: say so when you quote them", tool=TOOL)
        fields |= {"added_to": p.of, "advice": True, "by": "one or more judges, not the Court"}
        # `check` knows these headings: it warns when words below them are quoted as those of the Court.
        text = f"## {'Dissent' if p.kind == 'Dissenting opinion' else 'Separate opinion'}: {p.title}\n\n{text}"
    elif p.kind == "Advisory opinion":
        fields["legal_value"] = "an advisory opinion has no binding force of its own"
        info("an advisory opinion has no binding force of its own: say that it is one", tool=TOOL)
    info("the text also tells what the parties said: read around the words you quote", tool=TOOL)
    _law.save_document(
        a.out, safe_filename(f"ICJ_{p.case}_{p.day}_{p.title if p.of else p.kind}_{re.fullmatch(FILE, a.url)[2]}"), ".pdf", body, text, kind="document" if p.of else "judgment",  # type: ignore[index]
        title=f"{COURT}, {p.name}, {p.title}{f' ({p.of})' if p.of else ''}", fields=fields, source_url=a.url, retrieved_at=now_iso(), citation_url=a.url, min_text=0,
    )


def add_parser(top: Any) -> None:
    ic = top.add_parser("icj", help="International Court of Justice: the decisions of a case, and a check of a PDF that the user saved").add_subparsers(dest="cmd", required=True)
    p = ic.add_parser("list", help="Judgments, orders and advisory opinions of one case, with the opinions of single judges apart")
    p.add_argument("case", help="number of the case on icj-cij.org, such as 178, or its address")
    p.add_argument("--date", help="only the decision of this day, YYYY-MM-DD")
    p.set_defaults(fn=cmd_list)
    p = ic.add_parser("add", help="File a PDF of the Court that was saved in a browser, after checking which decision it is", description="Fazan does not download these PDFs: the site shows a check for people. The user saves one, and this command compares it with the page of the case.")
    p.add_argument("file")
    p.add_argument("url", help="address of the PDF on icj-cij.org, from `list`")
    p.add_argument("--via", choices=VIA, default="user", help="who saved it (default: user)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_add)
