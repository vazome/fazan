"""Decisions of constitutional courts by number, each from the site of the court itself: `fazan law const-courts text COUNTRY NUMBER`.

A number in an address proves nothing: these sites answer HTTP 200 for a decision they do not have, and set the number asked for on the
empty page. So the number, the court and the day are read in the decision, and a page that does not show all three is not saved. What the
editors of a site add (summaries, index words, press releases) is left out or marked as a note, and a separate opinion gets a heading.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import html
import io
import json
import re
from typing import Any, Callable
import unicodedata
import zipfile

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info, safe_filename
from fazan.passages import note

TOOL = "law"
IMAGE = "[IMAGE: see the page]"
SEPARATE = "## Separate opinion, not the decision of the court (heading added by Fazan)"
_RAISED = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_BLOCKS = {"p", "div", "li", "ul", "ol", "tr", "table", "blockquote", "section", "article", "pre", "dl", "dt", "dd", "h1", "h2", "h3", "h4", "h5", "h6", "hr"}


@dataclass(frozen=True)
class Page:
    body: bytes
    retrieved_at: str
    url: str
    doc: Any = None


@dataclass(frozen=True)
class Decision:
    """A decision whose number and day were read in its own text."""

    id: str
    day: str  # YYYY-MM-DD
    kind: str  # as the court calls it
    lines: list[str]
    page: Page
    citation_url: str
    ext: str = ".html"
    fields: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Court:
    name: str
    language: str
    authentic: str  # what the site says about its own text
    credit: str
    terms: str
    example: str
    parse: Callable[[str], Any]  # the number asked for, or None when it is not one of this court
    read: Callable[[Any], Decision]


# ---------------- shared ----------------


def _get(url: str, court: str, hint: str = "") -> Page:
    status, body, headers, final = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    if status in (404, 410):
        die(f"the site of the {court} has no page for this number: {url}. This does not show that there is no such decision{hint}", EXIT_NOT_FOUND, tool=TOOL)
    doc = _law._html_doc(body, headers) if status == 200 and body.strip() else None
    if doc is None:
        die(f"the site of the {court} answered HTTP {status} without a page, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)
    return Page(body, headers[RETRIEVED_AT], final, doc)


def _absent(court: str, asked: str, url: str, why: str) -> None:
    die(f"the page of the {court} does not show the decision {asked} ({why}), so nothing was saved: {url}", EXIT_NOT_FOUND, tool=TOOL)


def lines_of(root: Any) -> list[str]:
    """The text of a part of a page, one line for each paragraph, row or <br>. Nothing is left out."""
    def words(text: str | None) -> str:
        return re.sub(r"\s+", " ", text or "")

    def inside(el: Any) -> str:
        return words(el.text) + "".join(read(c) + words(c.tail) for c in el)

    def read(el: Any) -> str:
        if not isinstance(el.tag, str):
            return ""
        if el.tag == "br":
            return "\n"
        if el.tag == "img":
            return f" {IMAGE} "
        inner = inside(el)
        if el.tag == "sup" and re.fullmatch(r"\s*\d+\s*", inner):
            return inner.strip().translate(_RAISED)  # "10⁶" must not become 106
        if el.tag in ("td", "th") and len(el.getparent()) > 1:  # a row of one cell only sets the page
            return f" {' '.join(inner.split())} |"
        if el.tag == "li":
            around = el.getparent()
            mark = f"{[e for e in around if e.tag == 'li'].index(el) + 1}." if around is not None and around.tag == "ol" else "-"
            return f"\n{mark} {inner.strip()}\n"
        return f"\n{inner}\n" if el.tag in _BLOCKS else inner

    lines = (" ".join(line.split()).strip(" |") for line in _law.join_soft_hyphens(inside(root)).split("\n"))
    return [line for line in lines if line]


def day_in(text: str) -> list[str]:
    """The days written in a text, in words or as 26. 11. 2008, as YYYY-MM-DD."""
    numeric = {f"{y}{int(m):02d}{int(d):02d}" for d, m, y in re.findall(r"\b(\d{1,2})\. ?(\d{1,2})\. ?(\d{4})\b", text)}
    return [_law._iso_date(d) for d in sorted({*_law.dates_in(text), *numeric})]


# ---------------- Portugal ----------------

PT = "https://www.tribunalconstitucional.pt/tc/acordaos/"
PT_ADDRESS = r"//(?:www\.)?tribunalconstitucional\.pt/tc/acordaos/((?:19|20)\d{6})\.html"
PT_NUMBER = r"AC[ÓO]RD[ÃA]O(?: DO (?:TC|TRIBUNAL CONSTITUCIONAL))?(?: N\.?[ºO°]?\.?)? ?\d{1,4}/(?:\d{4}|\d\d)(?: DO (?:TC|TRIBUNAL CONSTITUCIONAL))?"
_PT_HEAD = re.compile(r"\bAC[ÓO]RD[ÃA]O\s*N[\W ºo]*(\d{1,4})\s*/\s*(\d{4}|\d\d)\b", re.I)
_PT_SIGNED = re.compile(r"^\W*(?:Lisboa|Tribunal Constitucional|Palácio Ratton|Porto|Coimbra|Évora)\b\D{0,60}(?=\d)", re.I)
_PT_OPINION = re.compile(r"^\W*(?:declaraç(?:ão|ões)(?: conjunta)?(?: de (?:voto|vencido))?|voto(?: de vencid[oa]| vencid[oa])?)\b.{0,60}$", re.I)


def _pt_parse(asked: str) -> tuple[int, int] | None:
    if address := re.search(PT_ADDRESS, asked, re.I) or re.fullmatch(r"((?:19|20)\d{6})", asked):
        return int(address[1][4:]), int(address[1][:4])
    if not (m := re.fullmatch(rf"(?:{PT_NUMBER}|\d{{1,4}}/(?:\d{{4}}|\d\d))", asked, re.I)):
        return None
    number, year = re.search(r"(\d+)/(\d+)", m[0]).groups()  # type: ignore[union-attr]
    return int(number), _year(year)


def _year(year: str) -> int:
    return int(year) if len(year) == 4 else int(year) + (1900 if int(year) > 50 else 2000)


def _pt_read(ref: tuple[int, int]) -> Decision:
    number, year = ref
    asked, court = f"{number}/{year}", "Constitutional Court of Portugal"
    url = f"{PT}{year}{number:04d}.html"
    page = _get(url, court)
    places = page.doc.xpath('//div[contains(concat(" ", @class, " "), " textoacordao ")]')
    lines = lines_of(places[0]) if places else []
    head = _PT_HEAD.search("\n".join(lines[:12]))
    if not head or "tribunal constitucional" not in " ".join(lines).lower():
        _absent(court, asked, url, "it has no text with a number, as for a number that was not given or not published")
    if (int(head[1]), _year(head[2])) != ref:  # type: ignore[index]
        _absent(court, asked, url, f"its text is headed {head[0]}")  # type: ignore[index]
    # The words of an earlier decision, quoted with its place and day, can come first; opinions, some with a day of their own, come last.
    opinions = [n for n, line in enumerate(lines) if _PT_OPINION.match(line)]
    signed = [n for n, line in enumerate(lines) if _PT_SIGNED.match(line) and day_in(line[:120])]
    first = [n for n in signed if not any(o < n for o in opinions)] or signed[:1]
    day = day_in(lines[first[-1]][:120])[0] if first else ""
    if day[:4] != str(year):
        _absent(court, asked, url, "the day of decision could not be read in its text")
    after = first[-1] + 1
    # The first long paragraph after the names, when these speak of a dissent and it has no title of its own.
    untitled = next((n for n in range(after, len(lines)) if len(lines[n]) > 250), len(lines))
    dissent = re.search(r"\bvencid[oa]\b|\bdeclaração\b", " ".join(lines[first[-1] : untitled]), re.I)
    start = min([o for o in opinions if o >= after] + ([untitled] if dissent else []), default=len(lines))
    out = lines[:start]
    for n in range(start, len(lines)):
        out += [SEPARATE, lines[n]] if n == start or n in opinions else [lines[n]]
    if dissent and start == len(lines):
        info("WARNING: the signatures speak of a dissent or a separate opinion, and none was found in the text: look at the page", tool=TOOL)
    return Decision(f"Acórdão {asked}", day, "Acórdão", out, page, url, fields={"separate_opinions": out.count(SEPARATE)})


# ---------------- France ----------------

FR = "https://www.conseil-constitutionnel.fr/decision/"
FR_ADDRESS = r"//(?:www\.)?conseil-constitutionnel\.fr/(?:decision/\d{4}/|node/)?(\d{4,}(?:_\d+)*[A-Z]{1,5}\d{0,2})(?:\.htm)?(?![\w.])"
FR_NUMBER = r"\d{2}(?:\d\d)?-\d{1,5}(?:/\d{1,5})* (?:DC|QPC|LP|LOM|FNR|L|AN|SEN|PDR|ELEC|REF|ORGA|RIP|I|D|AR16)"
FR_ECLI = r"ECLI:FR:CC:\d{4}:\d{2,4}\.\d+\.[A-Z]{1,4}\d{0,2}"
FR_NOTE = note("Conseil constitutionnel")
_FR_HEAD = re.compile(rf"Décision n° ({FR_NUMBER}) du (.+)")
_FR_EDITORS = re.compile(r"(?:JORF n°|Journal officiel du |Recueil, p\.|ECLI ?:)")


def _fr_parse(asked: str) -> str | None:
    """The number as the site writes it: "2020-858/859 QPC", "71-44 DC"."""
    if address := re.search(FR_ADDRESS, asked, re.I) or re.fullmatch(r"(\d{4,}(?:_\d+)*[A-Z]{1,5}\d{0,2})", asked, re.I):
        # "7144DC" is 71-44 DC, "2023849DC" 2023-849 DC: the year has four digits since 2000
        m = re.fullmatch(r"((?:20\d\d)|\d\d)(\d+(?:_\d+)*)([A-Z]+\d*)", address[1], re.I)
        return f"{m[1]}-{m[2].replace('_', '/')} {m[3].upper()}" if m else None
    if ecli := re.fullmatch(r"ECLI:FR:CC:\d{4}:(\d+)\.(\d+)\.(\w+)", re.sub(r"\s", "", asked), re.I):
        return f"{ecli[1].removeprefix('19') if len(ecli[1]) == 4 else ecli[1]}-{ecli[2]} {ecli[3].upper()}"  # 1999.419.DC is 99-419 DC
    text = re.sub(r"^(?:décision )?(?:n(?:°|o|º)s? ?)?(?=\d)", "", re.sub(r"\s*/\s*", "/", asked), flags=re.I).upper()
    return text if re.fullmatch(FR_NUMBER, text) else None


def _fr_read(number: str) -> Decision:
    court = "Conseil constitutionnel"
    short, count, kind = re.fullmatch(r"(\d+)-(\S+) (\w+)", number).groups()  # type: ignore[union-attr]
    url = f"{FR}{_year(short)}/{short}{count.replace('/', '_')}{kind}.htm"
    page = _get(url, court, ". A decision on joined cases has all their numbers: 2020-858/859 QPC")
    heads = [" ".join(h.text_content().split()) for h in page.doc.xpath("//article//h1 | //h1")]
    head = next((m for h in heads if (m := _FR_HEAD.fullmatch(h))), None)
    places = page.doc.xpath('//article//div[contains(@class, "field--name-field-contenu-original")]')
    lines = lines_of(places[0]) if places else []
    if not head or not lines:
        _absent(court, number, url, "it has no heading with a number, or no text")
    ecli = re.search(r"ECLI ?: ?FR ?: ?CC ?: ?(\d{4}) ?: ?(\d+)\.(\d+)\.(\w+)", "\n".join(lines[-6:]))
    if head[1] != number or ecli and (_year(ecli[2]), ecli[3], ecli[4]) != (_year(short), count.split("/")[0], kind):  # type: ignore[index]
        _absent(court, number, url, f"it holds the decision {head[1]}{f', {ecli[0]}' if ecli else ''}")  # type: ignore[index]
    text = " ".join(lines)
    if not ecli and number not in text:
        _absent(court, number, url, "its text does not carry the number")
    days = day_in(head[2])  # type: ignore[index]
    if len(days) != 1 or int(days[0][:4]) - _year(short) not in range(4):
        _absent(court, number, url, "its heading has no day")
    if days[0] not in day_in(text):
        info(f"WARNING: the day {days[0]} stands in the heading of the page, not in the text of the decision", tool=TOOL)
    # What follows the last words of the court: where it was printed, and its ECLI.
    end = next((n for n in range(max(0, len(lines) - 6), len(lines)) if _FR_EDITORS.match(lines[n])), len(lines))
    return Decision(
        number, days[0], "Décision", [*lines[:end], *(FR_NOTE + line for line in lines[end:])], page, url,
        fields={"ecli": re.sub(r"\s", "", ecli[0]) if ecli else None, "day_read_in": "text and heading" if days[0] in day_in(text) else "heading"},
    )


# ---------------- Italy ----------------

# The court's site for readers sends programs to a human check, so nothing here opens it. The court gives every decision as open data too,
# in three archives made for programs: the smallest is 14 MB, the largest 57, and the server sends them whole only.
IT = "https://dati.cortecostituzionale.it/opendata/distribuzione/pronunce/"
IT_PAGE = "https://www.cortecostituzionale.it/actionSchedaPronuncia.do?param_ecli="  # for people
IT_ADDRESS = r"//(?:www\.)?cortecostituzionale\.it/\S*(?:[?&]param_ecli=(?=ECLI)|\?(?=anno=))(ECLI:IT:COST:\d{4}:\d+|anno=\d{4}&numero=\d+)"
IT_ECLI = r"ECLI:IT:COST:\d{4}:\d{1,4}"
IT_KINDS = {"S": "Sentenza", "O": "Ordinanza", "D": "Decreto"}
IT_ARCHIVES = ((1956, 1980, "P_json1956_1980.zip"), (1981, 2000, "P_json1981_2000.zip"), (2001, 9999, "P_json2001_oggi.zip"))
_IT_DECIDED = re.compile(r"Così\s+(?:deciso|pronunciato)\b.{0,200}?\b(?:il|l'|lì)\s*(\d.{0,25}?\d{4})", re.I | re.S)
_IT_FILED = re.compile(r"Depositat[ao]\s+in\s+cancelleria\s+(?:il|l'|lì)\s*(\d.{0,25}?\d{4})", re.I | re.S)


def _it_parse(asked: str) -> tuple[int, int, str] | None:
    """(number, year, "S" or "O" when the kind was named)."""
    if m := re.search(r"ECLI:IT:COST:(\d{4}):(\d{1,4})(?!\d)", asked, re.I) or re.search(r"\banno=(\d{4})&numero=(\d{1,4})(?!\d)", asked):
        return int(m[2]), int(m[1]), ""
    m = re.fullmatch(r"(?:(sentenza|ordinanza|decreto|sent\.|ord\.)\s*)?(?:(?:n\.|n°|num\.)\s*)?(\d{1,4})\s*(?:/|del )\s*(\d{4})", asked, re.I)
    return (int(m[2]), int(m[3]), (m[1] or "")[:1].upper()) if m else None


def _it_records(year: int) -> tuple[list[dict[str, str]], str, str]:
    """(the decisions of a year, the address of the archive, when it came)."""
    name = next((n for first, last, n in IT_ARCHIVES if first <= year <= last), "")
    if not name or year > int(_law._today8()[:4]):
        die(f"the Constitutional Court of Italy has decisions from 1956 to today, and none of {year}", EXIT_USAGE, tool=TOOL)
    url = IT + name
    info("reading the open data of the court: up to 57 MB, kept for a day", tool=TOOL)
    status, body, headers, final = cached_get(url, timeout=180.0, ttl_s=86400, min_interval_s=2.0, largest=150_000_000, tool=TOOL)
    if status != 200:
        die(f"the open data of the Constitutional Court of Italy answered HTTP {status}, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as whole:
            inner = next(n for n in whole.namelist() if re.search(rf"(?<!\d){year}(?!\d)", n))
            with zipfile.ZipFile(io.BytesIO(whole.read(inner))) as one:
                raw = one.read(one.namelist()[0])
        try:
            told = raw.decode("utf-8")
        except UnicodeDecodeError:
            told = raw.decode("cp1252")
        rows = json.loads(told)["elenco_pronunce"]
        if not rows or not all(isinstance(r[k], str) for r in rows for k in ("numero_pronuncia", "anno_pronuncia", "ecli", "epigrafe", "testo", "dispositivo", "tipologia_pronuncia")):
            raise ValueError("records without the known fields")
    except (zipfile.BadZipFile, StopIteration, ValueError, KeyError, TypeError, IndexError):
        die(f"the open data of the Constitutional Court of Italy came in a form this command does not know, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)
    return rows, final, headers[RETRIEVED_AT]


def _it_lines(text: str, wrapped: bool) -> list[str]:
    """The paragraphs. The texts from before about 2002 are cut into lines of one width, and there a paragraph begins with spaces."""
    text = html.unescape(text.replace("&#13;", "\n\n")).replace("\r\n", "\n").replace("\t", " ")
    parts = re.split(r"\n(?=\s{3,}\S)|\n\s*\n" if wrapped else r"\n", text)
    return [line for p in parts if (line := " ".join(p.split())) and line != ":"]


def _it_read(ref: tuple[int, int, str]) -> Decision:
    number, year, kind = ref
    court, asked, ecli = "Constitutional Court of Italy", f"{number}/{year}", f"ECLI:IT:COST:{year}:{number}"
    rows, url, retrieved = _it_records(year)
    found = [r for r in rows if (r["numero_pronuncia"], r["anno_pronuncia"]) == (str(number), str(year))]
    if not found:
        die(f"the open data of the {court} have {len(rows)} decisions of {year}, and none with the number {number}. The archive is made anew once a week", EXIT_NOT_FOUND, tool=TOOL)
    r = found[0]
    if len(found) > 1 or r["ecli"] != ecli:
        _absent(court, asked, url, f"{len(found)} records have this number, the first with {r['ecli']}")
    form = IT_KINDS.get(r["tipologia_pronuncia"], r["tipologia_pronuncia"])
    if kind and kind != form[:1]:
        die(f"the decision {asked} of the {court} is a {form.lower()}. The two kinds share one count: compare it with where you read it", EXIT_USAGE, tool=TOOL)
    parts = [r[k] for k in ("epigrafe", "testo", "dispositivo")]
    wrapped = max((len(x.strip()) for p in parts for x in html.unescape(p).splitlines()), default=0) <= 100
    end = " ".join(html.unescape(r["dispositivo"]).split())
    if "LA CORTE COSTITUZIONALE" not in end.upper():
        _absent(court, asked, url, "its text does not name the court")
    read = lambda pattern: next(iter(day_in(m[1])), "") if (m := list(pattern.finditer(end))[-1:]) and (m := m[0]) else ""  # noqa: E731
    recorded = {k: "-".join(reversed(r.get(k, "").split("/"))) for k in ("data_decisione", "data_deposito")}
    decided, filed = read(_IT_DECIDED), read(_IT_FILED)
    if decided and recorded["data_decisione"] and decided != recorded["data_decisione"]:
        info(f"WARNING: the text says that the decision was made on {decided}, the data of the court say {recorded['data_decisione']}: the day of the text is taken", tool=TOOL)
    if not decided:
        info("WARNING: the text gives no day of decision, so the day is that of the court's data: compare it before you cite it", tool=TOOL)
    info("the open data leave out the titles of the parts (\"Ritenuto in fatto\", \"Considerato in diritto\"): what a party or a court below said can look like the court's own words", tool=TOOL)
    day, filed = decided or recorded["data_decisione"], filed or recorded["data_deposito"]
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", day) or int(day[:4]) not in (year, year - 1) or filed[:4] != str(year):
        _absent(court, asked, url, "its text and its data give no day that fits the number")
    head = [f"## Corte costituzionale, {ecli} ({form})"]
    college = _it_lines(r.get("collegio", ""), True)
    return Decision(
        ecli, day, form, [*head, *([" ".join(college)] if college else []), *(line for p in parts for line in _it_lines(p, wrapped))],
        Page(json.dumps(r, ensure_ascii=False, indent=1).encode(), retrieved, url), IT_PAGE + ecli, ".json",
        {"ecli": ecli, "file_numbers": asked, "filed": filed, "day_read_in": "text" if decided else "data of the court", "cut_from": f"{url.rsplit('/', 1)[1]}: the record of this decision, unchanged"},
    )


# ---------------- Czechia ----------------

CZ = "https://nalus.usoud.cz/Search/GetText.aspx?sz="
CZ_ADDRESS = r"//nalus\.usoud\.cz(?::443)?/Search/(?:GetText|ResultDetail)\.aspx\?(?:[^#\s]*&)?sz=((?:Pl|St|[1-4])-\d{1,5}-\d\d(?:_\d+)?)(?!\w)"
CZ_NUMBER = r"(?:PL|I|II|III|IV)\. ?[ÚU]S(?: ?-? ?ST\.)? ?\d{1,5}/\d\d(?: ?#\d{1,2})?"
CZ_ECLI = r"ECLI:CZ:US:\d{4}:(?:PL|[1-4])\.US\.\d{1,5}\.\d\d\.\d{1,2}"
CZ_NOTE = note("NALUS")
_SENATES = {"I": "1", "II": "2", "III": "3", "IV": "4"}
_CZ_OPINION = re.compile(r"^\W*(?:(?:\d{1,2}|[IVX]{1,4})[.)]\s*)?(?:Společné |Částečně )*(?:Odlišn|Souhlasn|Konkurující|Doplňující|Disent)\w*(?: stanovisk\w*)?\b.{0,200}$", re.I)


@dataclass(frozen=True)
class CzechRef:
    senate: str  # Pl, St (an opinion of the full court) or 1 to 4, as in the address
    number: int
    year: str  # two digits
    nth: int = 0  # which decision in this case; 0: not said
    decided: str = ""  # the year, when the ECLI gives it

    @property
    def name(self) -> str:
        court = {"Pl": "Pl. ÚS", "St": "Pl. ÚS-st."}.get(self.senate) or f"{next(k for k, v in _SENATES.items() if v == self.senate)}. ÚS"
        return f"{court} {self.number}/{self.year}"


def _cz_parse(asked: str) -> CzechRef | None:
    if m := re.search(CZ_ADDRESS, asked, re.I) or re.fullmatch(r"((?:Pl|St|[1-4])-\d{1,5}-\d\d(?:_\d+)?)", asked, re.I):
        senate, number, rest = m[1].split("-")
        year, _, nth = rest.partition("_")
        return CzechRef(senate.capitalize(), int(number), year, int(nth or 0))
    if re.fullmatch(CZ_ECLI, asked, re.I):
        _, _, _, decided, rest = asked.split(":")
        senate, _, number, year, nth = rest.split(".")
        return CzechRef(senate.capitalize(), int(number), year, int(nth), decided)
    m = re.fullmatch(r"(?:sp\. ?zn\. ?)?(PL|I|II|III|IV)\. ?[ÚU]S( ?-? ?ST\.)? ?(\d{1,5})/(\d\d)(?: ?#(\d{1,2}))?", asked, re.I)
    if not m or m[2] and m[1].upper() != "PL":
        return None
    return CzechRef("St" if m[2] else "Pl" if m[1].upper() == "PL" else _SENATES[m[1].upper()], int(m[3]), m[4], int(m[5] or 0))


def _cz_page(ref: CzechRef, nth: int) -> tuple[Page, str, str]:
    """(the page, the number and the day in its head). For a number it does not have, the site gives a page with an empty head."""
    page = _get(f"{CZ}{ref.senate}-{ref.number}-{ref.year}_{nth}", "Constitutional Court of Czechia")
    if not (heads := page.doc.xpath('//*[@id="lblRegistrySign"]')) or not page.doc.xpath('//td[@class="DocContent"]'):
        die(f"the site of the Constitutional Court of Czechia answered in a form this command does not know, which says nothing about the decision: {page.url}", EXIT_UPSTREAM, tool=TOOL)
    number, _, day = " ".join(heads[0].text_content().split()).partition(" ze dne ")
    return page, number, day


def _cz_read(ref: CzechRef) -> Decision:
    court = "Constitutional Court of Czechia"
    page, number, day = _cz_page(ref, ref.nth or 1)
    url = f"{CZ}{ref.senate}-{ref.number}-{ref.year}_{ref.nth or 1}"
    if not number:
        _absent(court, ref.name, url, "it has no number and no text, as for a number that the site does not know")
    if re.sub(r"\s", "", number) != re.sub(r"\s", "", ref.name):
        _absent(court, ref.name, url, f"it is headed {number}")
    if not ref.nth and (second := _cz_page(ref, 2))[1]:
        die(f"the case {ref.name} has more than one decision: of {day} (ask with \"{ref.name} #1\"), of {second[2]} (\"{ref.name} #2\"), and maybe later ones (#3 ...)", EXIT_USAGE, tool=TOOL)
    said = lambda name: " ".join(" ".join(e.text_content() for e in page.doc.xpath(f'//*[@id="{name}"]')).split())  # noqa: E731
    lines = lines_of(page.doc.xpath('//td[@class="DocContent"]')[0])
    days, text = day_in(day), " ".join(lines)
    if len(days) != 1 or days[0] not in day_in(text):
        _absent(court, ref.name, url, f"the day in its head ({day or 'none'}) does not stand in its text")
    if ref.decided and ref.decided != days[0][:4]:
        _absent(court, ref.name, url, f"it was decided in {days[0][:4]}, not in {ref.decided} as the ECLI says")
    # The page prints its own number in the first lines, when it prints one at all.
    own = re.search(r"sp\. ?zn\. ?((?:Pl|I|II|III|IV)\. ?ÚS(?: ?-? ?st\.)? ?\d+/\d\d)", " ".join(lines[:3])[:1200])
    if own and re.sub(r"\s", "", own[1]) != re.sub(r"\s", "", ref.name):
        info(f"WARNING: the first lines of the text name {own[1]}: see that this is the decision you mean", tool=TOOL)
    out: list[str] = []
    for n, line in enumerate(lines):
        if n > 5 and _CZ_OPINION.match(line) and not line.endswith((".", ",", ";", ":")):
            out.append(SEPARATE)
        out.append(line)
    form, printed, known = said("lblDecisionForm"), said("lblParallelQuotation"), said("lblPopularName")
    notes = [f"{CZ_NOTE}{label}: {words}" for label, words in (("Printed as", printed), ("Known as", known)) if words]
    return Decision(
        f"{ref.name}{f' #{ref.nth}' if ref.nth > 1 else ''}", days[0], form.capitalize(), [f"## Ústavní soud, {ref.name} ({form.lower()})", *out, *notes], page, url,
        fields={"file_numbers": ref.name, "decision_in_the_case": ref.nth or 1, "printed_as": printed, "separate_opinions": out.count(SEPARATE)},
    )


COURTS = {
    "pt": Court(
        "Tribunal Constitucional (Portugal)", "Portuguese", "no: the official version is the one in the archives of the court",
        "Tribunal Constitucional, Portugal (https://www.tribunalconstitucional.pt)", "Free to copy without aim of profit, with the source named", "268/2023", _pt_parse, _pt_read,
    ),
    "fr": Court(
        "Conseil constitutionnel (France)", "French", "published by the court itself; of the laws it reprints, only the Journal officiel counts",
        "Conseil constitutionnel (https://www.conseil-constitutionnel.fr)", "Free to copy: name the site, the number and the day, and do not change the words", "2023-849 DC", _fr_parse, _fr_read,
    ),
    "it": Court(
        "Corte costituzionale (Italy)", "Italian", "not said: open data of the court",
        "Corte costituzionale, dati aperti (https://dati.cortecostituzionale.it), CC BY-SA 3.0", "Name the source, say what you changed, and share a changed copy under the same licence", "1/2020", _it_parse, _it_read,
    ),
    "cz": Court(
        "Ústavní soud (Czechia)", "Czech", "no: only the signed originals and official copies are authentic",
        "Ústavní soud, NALUS (https://nalus.usoud.cz), available there free of charge; not an authentic text", "Free to use: name the source, say that it is free there, and that the text is not authentic", "Pl. ÚS 24/10", _cz_parse, _cz_read,
    ),
}


# ---------------- the command ----------------


def cmd_text(a: argparse.Namespace) -> None:
    court = COURTS[a.country]
    asked = " ".join(a.id.split())
    if (ref := court.parse(asked)) is None:
        die(f"{a.id!r} is no number of the {court.name}: write it like {court.example}, or give the address on the site of the court", EXIT_USAGE, tool=TOOL)
    d = court.read(ref)
    if d.day.replace("-", "") > _law._today8():
        die(f"the day read in the decision ({d.day}) has not come yet, so the text was not read rightly: {d.citation_url}", EXIT_UPSTREAM, tool=TOOL)
    text = "\n\n".join(d.lines)
    if SEPARATE in d.lines:
        info(f"what stands under \"{SEPARATE[3:]}\" are the words of single judges: never quote them as the decision", tool=TOOL)
    if pictures := text.count(IMAGE):
        info(f"WARNING: {pictures} image(s) are not in the text saved: look at them on {d.citation_url}", tool=TOOL)
    if len(text) < _law.MIN_TEXT:
        info(f"WARNING: the text is very short, maybe not the whole decision: compare it with {d.citation_url}", tool=TOOL)
    info("read around the words you quote: the text also tells what the parties said. It names no later decision", tool=TOOL)
    _law.save_document(
        a.out,
        safe_filename("".join(c for c in unicodedata.normalize("NFKD", f"{a.country.upper()}_CC_{d.id}") if not unicodedata.combining(c)).replace(". ", "_")),
        d.ext,
        d.page.body,
        text,
        kind="judgment",
        title=f"{court.name}, {d.id}, {d.day}",
        fields={
            "id": d.id, "jurisdiction": a.country, "official": True, "court": court.name, "title": f"{d.id}, {d.day}", "type": d.kind, "identity": "confirmed", "version_or_as_of": d.day, "decision_date": d.day,
            "language": court.language, "authentic": court.authentic, **d.fields, "credit": court.credit, "terms": court.terms,
        },
        source_url=d.page.url,
        retrieved_at=d.page.retrieved_at,
        citation_url=d.citation_url,
        min_text=0,
    )


def add_parser(top: Any) -> None:
    names = "; ".join(f"{code} = {c.name}" for code, c in COURTS.items())
    p = top.add_parser("const-courts", help=f"Decisions of constitutional courts by number ({', '.join(COURTS)})").add_subparsers(dest="cmd", required=True)
    p = p.add_parser("text", help="Download one decision (the page of the court and its text)", description=f"Saves one decision, when its number, court and day can be read in it. {names}. No search by words.")
    p.add_argument("country", choices=list(COURTS))
    p.add_argument("id", help="the number as the court writes it, or its address there: " + ", ".join(f"{code} {c.example!r}" for code, c in COURTS.items()))
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
