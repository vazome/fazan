"""Decisions of the Austrian courts, tribunals and some authorities, from RIS (CC BY 4.0): `fazan law at-courts search|text`.

RIS keeps decisions beside headnotes (Rechtssätze), which its editors write. A headnote carries the number of the decision,
or of sixty decisions, and is never saved as one: it only leads there. RIS says nothing of a parameter it does not know and
then gives everything, so each answer is compared with what was asked. Access and pace are those of fazan/at.py.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import re
from textwrap import shorten
from typing import Any, Iterable

from fazan import _law, at
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, die, emit, info, safe_filename
from fazan.passages import note

TOOL = "law"
API = "https://data.bka.gv.at/ris/api/v2.6/Judikatur"
FILES = "https://ogd.ris.bka.gv.at/Dokumente/"
NOTE = note("RIS")
CREDIT = _law.CREDITS["at"].partition(" The consolidated text")[0]
MAX_LEADS = 20  # decisions shown for one headnote


@dataclass(frozen=True)
class Court:
    application: str  # as RIS calls it
    name: str
    documents: str  # how the numbers of its documents begin
    number: str = ""  # how its case numbers look, when they cannot be mistaken
    ecli: str = ""  # the court in an ECLI
    judicial: bool = True


COURTS = {
    "justiz": Court("Justiz", "Supreme Court (OGH), and some decisions of the other civil and criminal courts", "JJ[TR]", r"\d{1,3} ?[a-zäöü]{1,5} ?\d{1,5}/\d\d ?[a-z]?(?: ?[-–] ?\d+)?", r"[A-Z]{2,4}\d{3,5}"),
    "vfgh": Court("Vfgh", "Constitutional Court (VfGH)", "JF[TR]", r"(?:[a-z]{1,2}|W ?[IVX]+)[ -]?\d{1,5}/(?:\d{4}|\d\d)(?:-\d+)?", "VFGH"),
    "vwgh": Court("Vwgh", "Supreme Administrative Court (VwGH)", "JW[TR]", r"(?:[a-z]{2} ?)?(?:\d{4}|\d\d)/\d\d/\d{4}", "VWGH"),
    "bvwg": Court("Bvwg", "Federal Administrative Court, since 2014", "BVWG", r"[a-z]\d{3} ?\d{7}-\d+", "BVWG"),
    "lvwg": Court("Lvwg", "administrative courts of the states, since 2014", "LVWG", r"K?LVwG\b.+|VGW-.+", r"LVWG[A-Z]*"),
    "dsk": Court("Dsk", "data protection authority (DSB, until 2013 DSK), which is no court", "DS[BK]", r"DSB-.+|.+[-/]DS[BK]/.+", "DSB", judicial=False),
    "asylgh": Court("AsylGH", "Asylum Court, 2008 to 2013", "ASYLGH", r"[a-z]\d{1,2} ?\d{3}\.?\d{3}-\d+/\d{4}"),
    "ubas": Court("Ubas", "Independent Federal Asylum Senate, until 2008", "UBAS"),
    "uvs": Court("Uvs", "independent administrative tribunals of the states, until 2013", "JU[TR]", r"UVS\b.+"),
    "umse": Court("Umse", "Environmental Tribunal, until 2013", "UMSE", r"US \d.+"),
    "bks": Court("Bks", "Federal Communications Tribunal, until 2013", "BKS", r".+-BKS/.+"),
    "verg": Court("Verg", "public procurement tribunals, until 2013", "VERG", r"VKS-.+"),
    "dok": Court("Dok", "disciplinary bodies for civil servants, which are no courts", "DK", judicial=False),
    "pvak": Court("Pvak", "supervision of staff representation, which is no court", "PVA", r".+-PVA[BK]/.+", "PVA[BK]", judicial=False),
    "gbk": Court("Gbk", "equal treatment commissions, whose opinions bind nobody", "GBK", r".*\bGBK .+", judicial=False),
}
_SUPREME = ("justiz", "vfgh", "vwgh")
_DOCUMENT = re.compile(rf"(?:{'|'.join(c.documents for c in COURTS.values())})[A-Z]*_[\w.-]+", re.I)
_ECLI = re.compile(r"ECLI:AT:([A-Z0-9]+):\d{4}:[\w.-]+", re.I)
_HEADNOTE_NUMBER = re.compile(r"RS\d{7}", re.I)
_OFFICE = re.compile(r"\d{4}-\d\.\d{3}\.\d{3}")  # the file numbers of all federal offices, so of two of these bodies
# The page of one decision on the site of RIS, which holds laws too.
ADDRESS = rf"(?:https?://)?(?:www\.|ogd\.)?ris\.bka\.gv\.at/(?:Dokument\.wxe\?(?:\S*&)?Dokumentnummer=|Dokumente/\w+/)({_DOCUMENT.pattern.removesuffix(r'[\w.-]+')}[\w-]+)"
# The parts of a document that the court or the body wrote. RIS prints everything else around them.
_WORDS = ("Kopf", "Betreff", "Spruch", "Text", "Begründung", "Rechtliche Beurteilung")
_FACTS = {"", "Gericht", "Entscheidende Behörde", "Entscheidende Kommission", "Disziplinarbehörde", "Entscheidungsdatum", "Geschäftszahl", "European Case Law Identifier"}
_BY_EDITOR = re.compile(r"\[Anm(?:erkung|\.)?[^\[\]]{0,30}Bearbeiter[^\[\]]*\]", re.I)


@dataclass(frozen=True)
class Decision:
    """A document as the list of RIS describes it."""

    id: str
    court: Court
    numbers: str  # "7Ob517/91 (7Ob518/91)"
    day: str  # YYYY-MM-DD
    ecli: str
    body: str  # who decided
    kind: str  # Erkenntnis, Beschluss, Bescheid, ...
    headnote: bool
    about: str  # by the editors
    leads: tuple[tuple[str, str, str, str], ...]  # of a headnote: (document, number, day, court) of its decisions
    xml: str
    attached: tuple[str, ...]

    @property
    def page(self) -> str:
        return f"{at.SITE}Dokument.wxe?Abfrage={self.court.application}&Dokumentnummer={self.id}"

    @property
    def judicial(self) -> bool:
        return self.court.judicial or bool(re.search(r"gericht", self.body, re.I))


def _key(number: str) -> str:
    """One case number, however it is spaced: "10 Ob 23/21m" and "10Ob23/21m", "W I-6/2016" and "WI6/2016"."""
    return re.sub(r"(?<=[a-z])-(?=\d)", "", re.sub(r"\s+", "", number).replace("–", "-").lower())


def _numbers(listed: str) -> list[str]:
    return [_key(n) for n in re.split(r"[;,()\n]|\bua\b|\bu\.a\.", listed) if n.strip()]


def _decision(data: dict[str, Any], court: Court) -> Decision:
    meta = data["Metadaten"]
    case = meta["Judikatur"]
    own = case.get(court.application) or {}
    number = meta["Technisch"]["ID"]
    files = [(f.get("ContentType"), u["DataType"], u["Url"]) for f in at._list((data.get("Dokumentliste") or {}).get("ContentReference")) for u in at._list((f.get("Urls") or {}).get("ContentUrl"))]
    texts = [t for t in at._list((own.get("Entscheidungstexte") or {}).get("item")) if isinstance(t, dict)]
    kind = str(own.get("Entscheidungsart") or "")
    return Decision(
        id=number,
        court=court,
        numbers="; ".join(" ".join(str(n).split()) for n in at._list((case.get("Geschaeftszahl") or {}).get("item"))),
        day=str(case.get("Entscheidungsdatum") or ""),
        ecli=str(case.get("EuropeanCaseLawIdentifier") or ""),
        body=str(own.get("Gericht") or own.get("EntscheidendeBehoerde") or own.get("Kommission") or court.name),
        kind="" if kind == "Undefined" else kind,
        # The commissions have no headnotes, and RIS gives their opinions no type.
        headnote=case.get("Dokumenttyp") != "Text" and not (court.application == "Gbk" and case.get("Dokumenttyp") is None),
        about=" ".join(str(own.get("Kurzinformation") or own.get("Leitsatz") or own.get("Kurzbezeichnung") or "").split()),
        leads=tuple((m[1], str(t.get("Geschaeftszahl") or ""), str(t.get("Entscheidungsdatum") or ""), str(t.get("Gericht") or "")) for t in texts if (m := re.search(r"Dokumentnummer=([\w-]+)", str(t.get("DokumentUrl"))))),
        xml=next((url for kind, form, url in files if kind == "MainDocument" and form == "Xml"), ""),
        attached=tuple(url for kind, _, url in files if kind == "Attachment"),
    )


def _ask(court: Court, *, headnotes: bool = False, **asked: str) -> tuple[list[Decision], int]:
    """(the newest hundred documents a search finds, how many there are). Without the type, RIS searches the headnotes only."""
    kind = "Dokumenttyp.SucheInRechtssaetzen" if headnotes else "Dokumenttyp.SucheInEntscheidungstexten"
    hits, total, _, url = at.answer(court.application, 1, api=API, **{kind: "true"}, **asked)
    try:
        found = [_decision(hit, court) for hit in hits]
    except (KeyError, TypeError, AttributeError):
        die(f"RIS described a decision in a way this command does not know: {url}", EXIT_UPSTREAM, tool=TOOL)
    if total and not found or any(d.headnote != headnotes for d in found):
        die(f"RIS did not answer what was asked, but something else: {url}; try again later", EXIT_UPSTREAM, tool=TOOL)
    return found, total


# ---------------- search ----------------


def _show(d: Decision) -> None:
    emit({
        "id": d.numbers, "title": f"{d.body} {d.numbers}", "court": d.body, "decision_date": _sure_day(d.day), **({"decision_type": d.kind} if d.kind else {}), **({"ecli": d.ecli} if d.ecli else {}),
        **({"note_by_editors": shorten(d.about, 200, placeholder=" ...")} if d.about else {}), "citation_url": d.page, "fetch": f"fazan law at-courts text {d.id}",
    })


def _sure_day(day: str) -> str | None:
    """The day RIS gives, unless it cannot be: a decision of 2001 is filed under 3001."""
    return day if re.fullmatch(r"\d{4}-\d\d-\d\d", day) and day.replace("-", "") <= _law._today8() else None


def cmd_search(a: argparse.Namespace) -> None:
    frm, to = (_law._check_date8(d, flag) for d, flag in ((a.frm, "--from"), (a.to, "--to")))
    words = " ".join(a.query.split())
    if a.limit < 1 or a.limit > 100:
        die("--limit goes from 1 to 100: read single decisions, never the whole list", EXIT_USAGE, tool=TOOL)
    if frm and to and frm > to:
        die("--from is later than --to", EXIT_USAGE, tool=TOOL)
    if not words and not (frm or to):
        die("give words, or days with --from and --to", EXIT_USAGE, tool=TOOL)
    asked = {name: value for name, value in (("Suchworte", words), ("EntscheidungsdatumVon", frm and _law._iso_date(frm)), ("EntscheidungsdatumBis", to and _law._iso_date(to))) if value}
    names = [a.court] if a.court else list(_SUPREME)
    shown = 0
    for name in names:
        found, total = _ask(COURTS[name], **asked)
        if any(frm and d.day.replace("-", "") < frm or to and d.day.replace("-", "") > to for d in found):
            die("RIS gave decisions of other days than those asked for, so its answer cannot be used; try again later", EXIT_UPSTREAM, tool=TOOL)
        info(f"{name}: {total} found, {min(total, a.limit, len(found))} shown, the newest first", tool=TOOL)
        for d in found[: a.limit]:
            _show(d)
        shown += len(found)
    others = "" if a.court else f". Searched: {', '.join(names)}. Ask for the others with --court"
    if not shown:
        die(f"RIS has no decision for this search{others}. That does not show that there is none: of the lower civil and criminal courts it has only a few", EXIT_NOT_FOUND, tool=TOOL)
    info(f"all the words are in the decision, in any place{others}", tool=TOOL)


# ---------------- one decision ----------------


@dataclass(frozen=True)
class Asked:
    form: str  # document, ecli, headnote or number
    value: str
    courts: tuple[Court, ...]

    def carried_by(self, d: Decision) -> bool:
        if self.form == "document":
            return d.id.lower() == self.value.lower()
        if self.form == "ecli":
            return d.ecli.lower() == self.value.lower()
        if self.form == "headnote":
            return d.ecli.upper().endswith(f":{self.value.upper()}")
        return _key(self.value) in _numbers(d.numbers)


def _asked(text: str, court: str | None) -> Asked:
    """What a person asked for, and the courts that can have it."""
    text = " ".join(text.split())
    if address := re.match(ADDRESS, text, re.I):
        text = address[1]
    chosen = (COURTS[court],) if court else ()
    if _DOCUMENT.fullmatch(text):
        return Asked("document", text, tuple(c for c in COURTS.values() if re.match(c.documents, text, re.I))[:1])
    if ecli := _ECLI.fullmatch(text):
        known = chosen or tuple(c for c in COURTS.values() if c.ecli and re.fullmatch(c.ecli, ecli[1], re.I))[:1]
        if not known:
            die(f"{ecli[1]} is not a court this command knows: name it with --court", EXIT_USAGE, tool=TOOL)
        return Asked("ecli", text, known)
    if _HEADNOTE_NUMBER.fullmatch(text):
        return Asked("headnote", text, (COURTS["justiz"],))
    text = re.sub(r"^(?:(?:OGH|VfGH|VwGH|BVwG|AsylGH|DSB|GZ|Zl\.?) ?:? )+", "", text, flags=re.I)
    # The Federal Administrative Court prints "W101 2345895-1/2E", and RIS files it without the last part.
    text = re.sub(r"^([a-z]\d{3} ?\d{7}-\d+)/\d+[a-z]+$", r"\1", text, flags=re.I)
    fitting = (COURTS["dsk"], COURTS["dok"]) if _OFFICE.fullmatch(text) else tuple(c for c in COURTS.values() if c.number and re.fullmatch(c.number, text, re.I))[:1]
    courts = chosen or fitting
    if not courts or not re.search(r"\d", text) or not re.fullmatch(r"[\w ./(),:*–-]+", text):
        die(
            f"{text!r} is not a number this command can tell a court from: write \"10 Ob 23/21m\", \"G 139/2019\", \"Ra 2015/08/0143\", an ECLI:AT:... or the document number of RIS. "
            f"For another number, name the court with --court: {', '.join(COURTS)}", EXIT_USAGE, tool=TOOL,
        )
    if courts[0].application == "AsylGH":
        text = text.replace(".", "")
    return Asked("number", text, courts)


def _look(asked: Asked, *, headnotes: bool) -> tuple[list[Decision], list[Decision]]:
    """(the documents with exactly this number, others whose number holds it)."""
    exact: list[Decision] = []
    near: list[Decision] = []
    for court in asked.courts:
        how = {"Geschaeftszahl": re.sub(r"(?<=[A-Za-z])-(?=\d)", " ", asked.value) if court.application == "Vfgh" else asked.value} if asked.form == "number" else {"Suchworte": asked.value}
        found, total = _ask(court, headnotes=headnotes, **how)
        right = [d for d in found if asked.carried_by(d)]
        if not right and total > len(found):
            die(f"RIS gave {total} documents for {asked.value!r}, and the first {len(found)} do not carry it: it did not understand the question, so this shows nothing. Try the ECLI", EXIT_UPSTREAM, tool=TOOL)
        exact += right
        near += [d for d in found if d not in right and asked.form == "number" and _key(asked.value) in _key(d.numbers)]
    return exact, near


def _lead(headnotes: list[Decision], asked: Asked) -> None:
    """Name the decisions behind a headnote, and end the run: a headnote is not a decision."""
    pages = ", ".join(d.page for d in headnotes[:3])
    leads = {lead[0]: lead for d in headnotes for lead in d.leads if asked.form != "number" or _key(asked.value) in _numbers(lead[1])}
    if asked.form != "number" and not leads:  # the administrative court links none, but its headnotes have number and day of the decision
        for d in headnotes[:1]:
            same = Asked("number", re.split(r"[;,(]", d.numbers)[0].strip(), (d.court,))
            leads = {t.id: (t.id, t.numbers, t.day, t.body) for t in _look(same, headnotes=False)[0] if t.day == d.day}
    if not leads:
        die(f"RIS has only a headnote for {asked.value}, written by its editors, and not the text of the decision, so nothing was saved: {pages}", EXIT_NOT_FOUND, tool=TOOL)
    for number, case, day, court in list(leads.values())[:MAX_LEADS]:
        emit({"id": case, "title": f"{court} {case}", "court": court, "decision_date": _sure_day(day), "fetch": f"fazan law at-courts text {number}"})
    more = f" The first {MAX_LEADS} of {len(leads)} are listed." if len(leads) > MAX_LEADS else ""
    die(f"for {asked.value} RIS has a headnote, written by its editors, and not a decision, so nothing was saved. It rests on the decisions listed: read one of those.{more} The headnote: {pages}", EXIT_USAGE, tool=TOOL)


def _resolve(asked: Asked) -> Decision:
    """The one decision with this number. Ends the run when there is none, or more than one."""
    exact, near = _look(asked, headnotes=False)
    if len(exact) == 1:
        return exact[0]
    if exact or near:
        for d in exact or near:
            _show(d)
        die(
            f"{len(exact)} decisions have the number {asked.value}: choose by the day, and ask with the document number under `fetch`" if exact
            else f"no decision has exactly the number {asked.value}; those listed have a longer one. Ask with the document number under `fetch` if one of them is meant", EXIT_USAGE, tool=TOOL,
        )
    if headnotes := _look(asked, headnotes=True)[0]:
        _lead(headnotes, asked)
    die(
        f"RIS has no decision {asked.value} ({', '.join(c.application for c in asked.courts)}). This does not show that there is none: it does not publish every decision, "
        "and of several decided together it may list only the first number", EXIT_NOT_FOUND, tool=TOOL,
    )
    raise AssertionError("unreachable")


def _lines(parts: Iterable[Any]) -> list[str]:
    raw = re.sub(rf"\s*{at._GLUE}\s*", " ", "".join(at._raw(part) for part in parts))
    plain = _law.join_soft_hyphens(re.sub(rf"[{at._HEAD}{at._SLANT}{at._UPRIGHT}]", "", raw))
    # A sign of a word processor's own font at the start of a line is the dot of a list.
    return [line for line in (re.sub(r"^[\uf000-\uf0ff]", "•", " ".join(line.split())) for line in plain.split("\n")) if line]


def _printed(root: Any, fields: dict[str, list[Any]]) -> tuple[list[str], list[str]]:
    """(the words of the decision, under the headings of RIS; what the editors added, as notes)."""
    out: list[str] = []
    notes: list[str] = []
    for name, parts in fields.items():
        if name not in _WORDS:
            if name not in _FACTS and (told := " ".join(_lines(parts))):
                notes.append(f"{NOTE}{name}: {told}")
            continue
        # The civil and criminal courts keep the story, the claims and the courts below apart from their own view.
        out.append(f"\n## {name}" + (" (before the court's own assessment)" if name == "Text" and "Rechtliche Beurteilung" in fields else "") + "\n")
        for line in _lines(parts):
            told = _BY_EDITOR.findall(line)
            out += [" ".join(_BY_EDITOR.sub(" ", line).split()), *(NOTE + t for t in told)]
    footnotes = [f"[{f.get('nr')}] {' '.join(''.join(f.itertext()).split())}" for f in root.iter("{*}fntext")]
    return [line for line in out if line] + (["\n## Fußnoten\n", *footnotes] if footnotes else []), notes


def _identity(asked: Asked, d: Decision, numbers: str, ecli: str) -> bool:
    """Whether the text itself carries what was asked for. It never prints the document number of RIS, which stands for the case number listed with it."""
    if asked.form != "ecli":
        return (_key(asked.value) if asked.form == "number" else _numbers(d.numbers)[0]) in _numbers(numbers)
    if ecli:
        return ecli.lower() == asked.value.lower()
    # Older decisions do not print their ECLI, but that of the administrative courts holds the case number.
    bare = lambda s: re.sub(r"[\W_]", "", s.lower())  # noqa: E731
    return bool(numbers) and bool(re.match(rf"(?:19|20)?{re.escape(bare(_numbers(numbers)[0]))}", bare(asked.value.rsplit(":", 1)[1])))


def cmd_text(a: argparse.Namespace) -> None:
    asked = _asked(a.id, a.court)
    d = _resolve(asked)
    if not d.xml.startswith(FILES):
        die(f"RIS names no text for {d.numbers}: open {d.page}", EXIT_UPSTREAM, tool=TOOL)
    status, body, headers, url = at._get(d.xml)
    root = at._parsed(body, status, d.xml)
    for mark in root.iter("{*}fnzeichen"):  # a raised number would stick to the word before it
        mark.text = f" [{''.join(mark.itertext()).strip()}]"
    for hyphen in root.iter("{*}gdash"):  # one that does not break the line: the page shows "B-VG"
        hyphen.text = "-"
    fields = at._fields(root)
    said = lambda name: " ".join(_lines(fields.get(name, [])))  # noqa: E731
    numbers, day = said("Geschäftszahl"), ".".join(reversed(d.day.split("-")))
    if not set(_numbers(numbers)) & set(_numbers(d.numbers)) or said("Entscheidungsdatum") != day or "Rechtssatz" in fields:
        die(f"RIS sent another document than {d.numbers} of {day} for {url}; try again later", EXIT_UPSTREAM, tool=TOOL)
    lines, notes = _printed(root, fields)
    if not any(not line.startswith((">", "\n## ")) for line in lines):
        die(f"RIS shows no words of this decision: open {d.page}", EXIT_UPSTREAM, tool=TOOL)

    identity = "confirmed" if _identity(asked, d, numbers, said("European Case Law Identifier")) else "unconfirmed"
    _law._warn_identity(identity, asked.value)
    decided = _sure_day(d.day)
    if not decided:
        info(f"WARNING: RIS dates this decision {d.day or 'nowhere'}, which cannot be right: take the day from its text", tool=TOOL)
    if not d.judicial:
        info(f"this is a document of an authority ({d.body}), not a judgment of a court", tool=TOOL)
    if notes:
        info("the lines marked `RIS note, not law` are by the editors: do not quote them as the decision", tool=TOOL)
    missing = [what for what, so in ((f"attached files that were not read: {', '.join(d.attached)}", bool(d.attached)), ("pictures or signs, marked in the text", any(at.IMAGE in line or at.SIGN in line for line in lines))) if so]
    if missing:
        info(f"WARNING: a part of this decision is not in the text saved: {'; '.join(missing)}", tool=TOOL)
    _law.save_document(
        a.out,
        safe_filename(f"AT_{d.id}"),
        ".xml",
        body,
        "\n".join([*notes, *lines]).strip(),
        kind="judgment" if d.judicial else "document",
        title=f"{d.body} {d.numbers}",
        fields={
            "id": d.numbers, "jurisdiction": "at", "official": True, "court": d.body, "title": f"{d.body} {d.numbers}", "identity": identity, "version_or_as_of": decided, "decision_date": decided,
            **({} if decided else {"date_on_ris": d.day}), **({"decision_type": d.kind} if d.kind else {}), **({"ecli": d.ecli} if d.ecli else {}), "ris_document": d.id,
            **({"not_read": "; ".join(missing)} if missing else {}), "credit": CREDIT,
        },
        source_url=url,
        retrieved_at=headers[RETRIEVED_AT],
        citation_url=d.page,
        min_text=0,
    )


def add_parser(top: Any) -> None:
    courts = top.add_parser("at-courts", help="Austrian courts and tribunals, and the data protection authority, from RIS").add_subparsers(dest="cmd", required=True)
    listed = "; ".join(f"{name} = {c.name}" for name, c in COURTS.items())
    p = courts.add_parser("search", help="Search the decisions by words and by the day they were made")
    p.add_argument("query", nargs="?", default="", help="Words, in German, all of which are in the decision; optional with --from or --to")
    p.add_argument("--court", choices=list(COURTS), help=f"{listed}; default: {', '.join(_SUPREME)}")
    p.add_argument("--from", dest="frm", help="Decided on or after YYYYMMDD")
    p.add_argument("--to", help="Decided on or before YYYYMMDD")
    p.add_argument("--limit", type=int, default=10, help="for each court (default: 10)")
    p.set_defaults(fn=cmd_search)
    p = courts.add_parser("text", help="Download one decision (official XML and its text), never a headnote")
    p.add_argument("id", help='"10 Ob 23/21m", "G 139/2019", "Ra 2015/08/0143", ECLI:AT:..., the document number of RIS (JJT_...) or the address of its page')
    p.add_argument("--court", choices=list(COURTS), help="for a number that does not show its court")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
