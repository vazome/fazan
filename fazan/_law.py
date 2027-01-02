"""What the law sources share: dates, page parsing and how long an answer may be reused."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import date
import re
import shutil
import subprocess
from typing import Any
import warnings

from lxml import etree, html as lxml_html

from fazan._http import EXIT_USAGE, die, info, write_artifact
from fazan import japanese, pdfium
from fazan.act import PLACES

TOOL = "law"
# Inserted articles: "5 bis" in Spanish and French is 5a in English, "369 septvicies" 369z and "369 septvicies bis" 369za.
LATIN = dict(zip(
    "bis ter quater quinquies sexies septies octies nonies decies undecies duodecies terdecies quaterdecies quindecies sexdecies "
    "septdecies octodecies novodecies vicies unvicies duovicies tervicies quatervicies quinvicies sexvicies septvicies".split(),
    "abcdefghijklmnopqrstuvwxyz",
))
# One word of such a number; some acts go on to "novosexagies" in one word, others to "ter septdecies" in two.
_LATIN_WORD = (
    r"(?:bis|ter|qu[aá]r?ter|quinquies|sexies|septies|octies|nonies"
    r"|(?:(?:un|duo|ter|quater|quin(?:ques)?|sex|sept|octo|novo?) ?)?(?:decies|vicies|tricies|quadragies|quinquagies|sexagies|quagies))"
)
ORDINAL = f"{_LATIN_WORD}(?: {_LATIN_WORD})?"
FRESH_S = 900  # law is fetched anew for each piece of work; one piece of work may reuse an answer for 15 minutes

# The credit each publisher asks for in a copy of its texts: docs/source-terms.md.
_BOE = "Basado en datos de la Agencia Estatal Boletín Oficial del Estado (https://www.boe.es)."
CREDITS = {
    "es": _BOE,
    "es_consolidated": f"{_BOE} Texto consolidado de carácter meramente informativo.",
    **{c.code: c.credit for c in PLACES.values()},
    "echr": "© ECHR-CEDH",
}

_TRANSITION = "transitional rules may still apply it to older cases"

MONTHS = {
    name: i % 12 + 1
    for i, name in enumerate(
        (
            "january february march april may june july august september october november december "
            "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre "
            "janvier février mars avril mai juin juillet août septembre octobre novembre décembre "
            "januar februar märz april mai juni juli august september oktober november dezember "
            "jänner feber märz april mai juni juli august september oktober november dezember "
            "januari februari maart april mei juni juli augustus september oktober november december "
            "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre "
            "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro "
            "januar februar marts april maj juni juli august september oktober november december "
            "januar februar mars april mai juni juli august september oktober november desember "
            "januari februari mars april maj juni juli augusti september oktober november december "
            "ocak şubat mart nisan mayıs haziran temmuz ağustos eylül ekim kasım aralık "
            "tammikuuta helmikuuta maaliskuuta huhtikuuta toukokuuta kesäkuuta heinäkuuta elokuuta syyskuuta lokakuuta marraskuuta joulukuuta"
        ).split()
    )
}
LANG_3_TO_2 = {
    "ENG": "EN", "SPA": "ES", "FRA": "FR", "DEU": "DE", "ITA": "IT",
    "POR": "PT", "NLD": "NL", "CAT": "CA", "SWE": "SV", "POL": "PL",
    "ELL": "EL", "CES": "CS", "DAN": "DA", "FIN": "FI", "RON": "RO",
    "HUN": "HU", "BUL": "BG", "HRV": "HR", "SLK": "SK", "SLV": "SL",
    "EST": "ET", "LAV": "LV", "LIT": "LT", "MLT": "MT", "GLE": "GA",
}


# "1er janvier 2022" is set with a raised "er", which lands on a line of its own.
DATE = rf"\b(\d{{1,2}})\s?(?:er|st|nd|rd|th|\.?[ºo°]|\.(?= ?[JFMASOND]))?\s+(?:de\s+|päivä(?:nä|n|ä|stä|än)\s+)?({'|'.join(MONTHS)})\s+(?:del?\s+)?(\d{{4}})\b"
DAY = f"(?:{re.sub(r'\((?!\?)', '(?:', DATE)})"
# A date given as a limit, not as part of the name of an act ("Regulation ... of 30 June 2021").
LIMIT = re.compile(
    rf"\b(?:before|prior to|until|after|as of|from|on|by|between|antes del?|hasta|a partir del?|después del?|desde|entre|avant|jusqu'au|après|à compter du|à partir du|dès|depuis"
    rf"|vor|nach|ab|seit|bis|zum|am|mit|vóór|voor|na|vanaf|tot|met ingang van|sinds|op|dal|dall'|entro|prima del|dopo il|fino al|até|até ao?|após|depois de|em|ennen|viimeistään|fra|frå|från|før|inden|innan|etter|efter|senest|senast)\s+(?:el |le |la |du |dem |den |zum |il |l')?(?:día )?{DAY}", re.I
)


# Estonian puts the year first or last and gives the month an ending: "2022. aasta 1. augustil", "1. juulist 2002".
_ESTONIAN_MONTHS = "jaanuar veebruar märts aprill mai juuni juuli august septemb oktoob novemb detsemb".split()
_ESTONIAN = re.compile(rf"\b(?:(\d{{4}})\. a(?:asta)?\.? )?(\d{{1,2}})\. ({'|'.join(_ESTONIAN_MONTHS)})\w*(?: (\d{{4}})\b)?", re.I)


_CZECH_MONTHS = "ledna února března dubna května června července srpna září října listopadu prosince".split()
_CZECH = re.compile(rf"\b(\d{{1,2}})\.\s*({'|'.join(_CZECH_MONTHS)})\s+(\d{{4}})\b", re.I)


# Latvian: "2022. gada 31. jūlijam".
_LATVIAN_MONTHS = "janvār februār mart aprīl maij jūnij jūlij august septembr oktobr novembr decembr".split()
_LATVIAN = re.compile(rf"\b(\d{{4}})\. ?gada (\d{{1,2}})\. ?({'|'.join(_LATVIAN_MONTHS)})", re.I)
# "1. novembra 2022", "pred 1. novembrom 2022"
_SLOVAK_MONTHS = "január február marc apríl máj jún júl august septemb októb novemb decemb".split()
_SLOVAK = re.compile(rf"\b(\d{{1,2}})\.\s*({'|'.join(_SLOVAK_MONTHS)})(?:r?(?:a|om|u|i))\s+(\d{{4}})\b", re.I)

# "2025 წლის 1 იანვრიდან": the endings of the months are left out here.
GEORGIAN_MONTHS = "იანვრ თებერვლ მარტ აპრილ მაის ივნის ივლის აგვისტ სექტემბრ ოქტომბრ ნოემბრ დეკემბრ".split()
_GEORGIAN = re.compile(rf"\b(\d{{4}}) წლის (\d{{1,2}}) ({'|'.join(GEORGIAN_MONTHS)})")

# "2026 թվականի հունվարի 1-ից", "2020 թ. մարտի 16-ից"
ARMENIAN_MONTHS = "հունվար փետրվար մարտ ապրիլ մայիս հունիս հուլիս օգոստոս սեպտեմբեր հոկտեմբեր նոյեմբեր դեկտեմբեր".split()
_ARMENIAN = re.compile(rf"\b(\d{{4}})\s*(?:թվականի|թ[.\u2024])\s*({'|'.join(ARMENIAN_MONTHS)})ի\s+(\d{{1,2}})(?!\d)", re.I)


# "z dniem 1 stycznia 2026 r."
_POLISH_MONTHS = "stycznia lutego marca kwietnia maja czerwca lipca sierpnia września października listopada grudnia".split()
_POLISH = re.compile(rf"\b(\d{{1,2}}) ({'|'.join(_POLISH_MONTHS)}) (\d{{4}})\b", re.I)


# "2021년 1월 1일"
_KOREAN = re.compile(r"(?<!\d)(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일")


def dates_in(text: str) -> list[str]:
    """Dates written out in English, Spanish, French, German, Dutch, Italian, Portuguese, Danish, Norwegian, Swedish, Finnish, Estonian, Czech, Slovak, Latvian, Polish, Turkish, Georgian, Armenian, Korean, Japanese or Chinese (years of the Republic), as YYYYMMDD."""
    text = text.replace(pdfium.UNSURE, "")  # a line end of a PDF can cut the name of a month
    estonian = {f"{before or after}{_ESTONIAN_MONTHS.index(m.lower()) + 1:02d}{int(d):02d}" for before, d, m, after in _ESTONIAN.findall(text) if before or after}
    czech = {f"{y}{_CZECH_MONTHS.index(m.lower()) + 1:02d}{int(d):02d}" for d, m, y in _CZECH.findall(text)}
    slovak = {f"{y}{_SLOVAK_MONTHS.index(m.lower()) + 1:02d}{int(d):02d}" for d, m, y in _SLOVAK.findall(text)}
    latvian = {f"{y}{_LATVIAN_MONTHS.index(m.lower()) + 1:02d}{int(d):02d}" for y, d, m in _LATVIAN.findall(text)}
    georgian = {f"{y}{GEORGIAN_MONTHS.index(m) + 1:02d}{int(d):02d}" for y, d, m in _GEORGIAN.findall(" ".join(text.split()))}
    polish = {f"{y}{_POLISH_MONTHS.index(m.lower()) + 1:02d}{int(d):02d}" for d, m, y in _POLISH.findall(text)}
    armenian = {f"{y}{ARMENIAN_MONTHS.index(m.lower()) + 1:02d}{int(d):02d}" for y, m, d in _ARMENIAN.findall(text)}
    korean = {f"{y}{int(m):02d}{int(d):02d}" for y, m, d in _KOREAN.findall(text)}
    return sorted({f"{y}{MONTHS[m.lower()]:02d}{int(d):02d}" for d, m, y in re.findall(DATE, text, re.I)} | estonian | czech | slovak | latvian | polish | georgian | armenian | korean | japanese.dates(text))


_US_MONTHS = "January February March April May June July August September October November December".split()
_US_DATE = re.compile(rf"\b({'|'.join(f'{m[:3]}(?:{m[3:]}|t?\\.)' if m != 'May' else m for m in _US_MONTHS)})\s+(\d{{1,2}}),\s+(\d{{4}})\b")
_NUMERIC = re.compile(r"(?<![\d./-])(\d{1,2})(?:\. ?(\d{1,2})\. ?|/(\d{1,2})/|-(\d{1,2})-)(\d{4})(?![\d/-])")


def us_dates(text: str) -> list[str]:
    """Dates written the American way, as YYYYMMDD."""
    return sorted({f"{y}{next(n for n, name in enumerate(_US_MONTHS, 1) if name[:3] == m[:3]):02d}{int(d):02d}" for m, d, y in _US_DATE.findall(text)})


def numeric_dates(text: str, *, day_first: bool) -> list[str]:
    """Dates in numbers, such as 01.07.2025, 1. 7. 2025, 1/7/2025 and 1-7-2025, as YYYYMMDD. When nothing says that the day comes
    first, as in North America, both dates that the numbers can mean are given: neither is guessed."""
    out = set()
    for a, *b, year in _NUMERIC.findall(text):
        one, two = int(a), int("".join(b))
        for day, month in {(one, two)} if day_first else {(one, two), (two, one)}:
            try:
                out.add(date(int(year), month, day).strftime("%Y%m%d"))
            except ValueError:
                continue
    return sorted(out)


def _check_date8(val: str | None, flag: str) -> str | None:
    if val is None:
        return None
    clean = val.replace("-", "").strip()
    if not re.fullmatch(r"\d{8}", clean):
        die(f"{flag} must be YYYY-MM-DD or YYYYMMDD, got {val!r}", EXIT_USAGE, tool=TOOL)
    try:
        date.fromisoformat(_iso_date(clean))
    except ValueError:
        die(f"{flag} is not a real date: {val!r}", EXIT_USAGE, tool=TOOL)
    return clean


def to_come(day: str, more: str = "") -> str:
    """Why nobody can give the law of this day yet, "" for today and every day before it."""
    return f"{_iso_date(day)} is still to come: nobody can say yet what the law will be{more}" if day > _today8() else ""


def refuse_to_come(day: str, more: str = "") -> str:
    if told := to_come(day, more):
        die(told, EXIT_USAGE, tool=TOOL)
    return day


def day_asked(given: str | None, flag: str = "--as-of") -> str:
    """The day for which a text of the law is asked: today when none is given, and never one still to come, for which any source would give today's words."""
    return refuse_to_come(_check_date8(given, flag) or _today8())


def _iso_date(date8: str) -> str:
    return f"{date8[:4]}-{date8[4:6]}-{date8[6:8]}"


def which(group: str, kind: str, places: Iterable[Any], *, plural: str = "", note: str = "") -> None:
    """Ends a search that got the name of a group, such as ch-cantons, in place of the code of one of its places."""
    places = list(places)
    many = plural or f"{kind}s"
    listed = ", ".join(f"{p.code} ({p.name})" for p in places)
    extra = f". {note}" if note else ""
    die(
        f"choose one {kind} in place of {group}, for example `fazan search --in {places[0].code} WORDS` "
        f"(or `fazan law {places[0].code} search WORDS`). Available {many}: {listed}{extra}",
        EXIT_USAGE,
        tool=TOOL,
    )


def days_between(before: str, after: str) -> int:
    """How many days after `before` the day `after` is, below 0 when it is earlier."""
    return (date.fromisoformat(_iso_date(after)) - date.fromisoformat(_iso_date(before))).days


def _today8() -> str:
    return date.today().strftime("%Y%m%d")


def _html_doc(body: bytes, headers: dict[str, str]) -> Any:
    """Parse a page in the charset the server declares, else UTF-8 (lxml alone would guess Latin-1). None if it has no text."""
    charset = re.search(r"charset=[\"']?([\w-]+)", headers.get("content-type", ""), re.I)
    try:
        doc = lxml_html.document_fromstring(body, parser=lxml_html.HTMLParser(encoding=charset[1] if charset else "utf-8"))
    except etree.ParserError:
        return None
    for bad in doc.xpath("//script|//style"):
        bad.drop_tree()
    return doc if doc.text_content().strip("\ufeff \r\n\t\xa0") else None


def _numbers(doc: Any, pattern: str) -> list[str]:
    """Matches of pattern in the page, in order. A number may be split over tags, or touch the next paragraph's."""
    return re.findall(pattern, " ".join(" ".join(doc.itertext()).split())) + re.findall(pattern, doc.text_content())


def _warn_identity(identity: str, what: str) -> None:
    if identity != "confirmed":
        info(f"WARNING: {what}: the text does not clearly identify itself as this document; check it before citing", tool=TOOL)


MIN_TEXT = 200  # characters; less means a scan


def join_soft_hyphens(text: str) -> str:
    """Undo line-end hyphenation marked with a soft hyphen (U+00AD), which would break exact-quote searches. No number is cut: there it is a hyphen that a PDF prints."""
    text = re.sub(r"(?<=\d)\u00ad\s*(?=\d)", "-", text)
    return re.sub("\u00ad[ \\t]*\\n\\s*", "", text).replace("\u00ad", "")


# Poppler reports a damaged part, leaves it out and still ends well. These parts hold no text. Without the "default config" of its layers
# a PDF shows them all: in four judgments of the EFTA Court, PDFium found the same words.
_NO_TEXT_LOST = re.compile(r"colou?r ?space|annotation|appearance|destination|link action|shading|pattern|image|JBIG2|CCITT|DCT|JPX|JPEG|Expected the default config", re.I)


NO_PDFTOTEXT = "pdftotext is not installed: sudo apt install poppler-utils, brew install poppler, or winget install oschwartz10612.Poppler"
HYPHENS_LOST = "pdftotext may have dropped a hyphen at the end of a line on page(s) {}, and its place was not found: compare numbers and words with a hyphen with the PDF"
HYPHENS_UNCHECKED = "pdftotext can drop a hyphen at the end of a line, and that could not be checked in this PDF: compare words with a hyphen with the page"


def _poppler(*command: str, body: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    """Git for Windows brings a `pdftotext` of Xpdf, which knows neither these options nor a PDF from the standard input: as good as none."""
    run = subprocess.run(command, input=body, capture_output=True, timeout=120)
    if b"Glyph & Cog" in run.stderr and b"Poppler" not in run.stderr:
        raise FileNotFoundError(command[0])
    return run


def has_pdftotext() -> bool:
    try:
        return bool(shutil.which("pdftotext") and _poppler("pdftotext", "-v"))
    except (OSError, subprocess.TimeoutExpired):
        return False


def pdftotext(source: str, *options: str, body: bytes | None = None) -> tuple[str, str]:
    """(text in reading order, problem). A text that misses a part comes back as "" with the problem, never as the whole.
    Each page ends with a form feed.

    source: a path, or "-" for body."""
    try:
        run = _poppler("pdftotext", "-enc", "UTF-8", *options, source, "-", body=body)
    except FileNotFoundError:
        return "", NO_PDFTOTEXT
    except subprocess.TimeoutExpired:
        return "", "pdftotext did not finish; the PDF has no text here"
    told = run.stderr.decode("utf-8", "replace").strip()
    damage = [line for line in told.splitlines() if "Error" in line and not _NO_TEXT_LOST.search(line)]
    if run.returncode or damage:
        return "", f"pdftotext could not read the whole PDF: {(damage or [told])[0][:200]}"
    return run.stdout.decode("utf-8", "replace"), ""


def page_text(body: bytes) -> tuple[str, str]:
    """(The article of a web page, the headings and paragraphs left out of it). The extraction drops menus, but also titles and news."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        import trafilatura
    tree = trafilatura.load_html(body)
    blocks = [] if tree is None else [" ".join(b.text_content().split()) for b in tree.xpath("//body//*[self::h1 or self::h2 or self::h3 or self::h4 or self::h5 or self::h6 or self::p]")]
    text = trafilatura.extract(body, include_links=True, include_tables=True) or ""
    plain = lambda s: re.sub(r"\W+", "", re.sub(r"\]\([^)\s]*\)", "", s))  # noqa: E731  (the text has the marks of Markdown)
    kept = plain(text)
    rest = [b for b in dict.fromkeys(blocks) if plain(b) and plain(b) not in kept]
    return text, "\n\n## Left out of the text above (menus, titles, side texts)\n\n" + "\n\n".join(rest) if rest else ""


def pdf_text(body: bytes) -> str:
    """The whole PDF in reading order, or "" with a warning. PDFium reads it when `pdftotext` is missing.

    `pdfium.UNSURE` stands where a word is cut at a line end and nothing tells whether it has a hyphen. Who only looks for words takes it out."""
    text, problem = pdftotext("-", body=body)
    texts = text.split("\f")
    if problem == NO_PDFTOTEXT:
        pages, unread = pdfium.read(body, places=True)
        unread = unread or pdfium.damage(body)
        hyphens = pdfium.Hyphens([p.text for p in pages])
        problem = f"the PDF cannot be read whole: {unread}" if unread else ""
        texts = [] if unread else [hyphens.settled(p.text) for p in pages]
        if unsure := [str(n) for n, p in enumerate(pages, 1) if not p.ordered and not unread]:
            info(f"WARNING: the order of the text on page(s) {', '.join(unsure)} is not certain (columns, tables, notes in the margin): compare quotations with the PDF", tool=TOOL)
    elif text.strip() and len(pages := pdfium.lines_of(pdftotext("-", "-bbox-layout", body=body)[0])) == len(texts) - 1:
        hyphens = pdfium.Hyphens(["\n".join(line for block in p for line in block) for p in pages])
        mended = [hyphens.restored(t, p) for t, p in zip(texts, pages)]
        texts = [*(t for t, _ in mended), texts[-1]]
        if lost := [str(n) for n, (_, whole) in enumerate(mended, 1) if not whole]:
            info(f"WARNING: {HYPHENS_LOST.format(', '.join(lost))}", tool=TOOL)
    elif text.strip():
        info(f"WARNING: {HYPHENS_UNCHECKED}", tool=TOOL)
    if problem:
        info(f"WARNING: {problem}", tool=TOOL)
    return join_soft_hyphens("\n".join(texts)).strip()


def scanned_pages(body: bytes) -> list[int]:
    """The pages of a PDF that show much more than their few readable words: scans, maps, text drawn as curves."""
    def count(text: str) -> int:  # Chinese and Japanese set no spaces: two of their characters count as a word
        return len(text.split()) + len(re.findall(r"[ぁ-ヿ㐀-鿿]", text)) // 2

    def hidden(words: int, dark: float) -> bool:
        # In real documents 100 printed words blacken about 2% of a page, and a logo or a line less than 1%.
        return words < 80 and dark > 1.5 + 0.03 * words

    def run(*command: str) -> bytes:
        return _poppler(*command, body=body).stdout

    out = []
    try:
        for n, page in enumerate(run("pdftotext", "-enc", "UTF-8", "-", "-").split(b"\f")[:-1], 1):
            words = count(page.decode("utf-8", "replace"))
            if words < 80:
                dots = run("pdftoppm", "-gray", "-r", "20", "-f", str(n), "-l", str(n), "-").split(b"\n", 3)[3]
                if hidden(words, 100 * sum(dot < 170 for dot in dots) / len(dots)):
                    out.append(n)
        return out
    except FileNotFoundError:  # poppler is not installed
        pages, problem = pdfium.read(body, dark=True)
        out = [n for n, p in enumerate(pages, 1) if hidden(count(p.text), p.dark)]
    except (OSError, IndexError, subprocess.TimeoutExpired) as exc:
        problem = str(exc)
    if problem:
        info("WARNING: the PDF could not be searched for scanned pages: compare its text with the pages", tool=TOOL)
    return out


def unordered(body: bytes) -> list[int]:
    """The pages of a PDF whose order of lines is not certain, when PDFium read them."""
    return [] if has_pdftotext() else [n for n, p in enumerate(pdfium.read(body, places=True)[0], 1) if not p.ordered]


def told_scans(body: bytes, name: str) -> dict[str, list[int]]:
    """Warn of the pages of a PDF whose words are not in its text; what to record about them, and about pages whose order is not certain."""
    told = {"check_reading_order_pages": order} if (order := unordered(body)) else {}
    if not (scans := scanned_pages(body)):
        return told
    info(f"WARNING: {name}: page(s) {', '.join(map(str, scans))} show more than can be read from them (scans, maps or drawn text), and that is missing from the text saved: read them with OCR", tool=TOOL)
    return {**told, "scanned_pages": scans}


def save_document(
    out: str, base: str, ext: str, body: bytes, text: str, *, kind: str, title: str, fields: dict[str, Any], source_url: str, retrieved_at: str, citation_url: str,
    min_text: int = MIN_TEXT, scans: bool = True,
) -> None:
    """Save a file as it came, and its text as Markdown. fields are recorded, `version_or_as_of` among them; with `official` False the text does not call itself official.

    min_text: fewer characters mean a scan; 0 for text that was made from data. scans: False when the text is only a part of the file, so that
    its other pages say nothing."""
    fmt = ext[1:]
    common = {"kind": kind, "source_url": source_url, "retrieved_at": retrieved_at, "citation_url": citation_url, "version_or_as_of": fields.pop("version_or_as_of", None)}
    write_artifact(out, base + ext, body, **common, extra={**fields, "format": fmt})
    if len(text) < min_text:
        info(f"WARNING: {base}{ext} has almost no readable text (a scan?): read it with OCR", tool=TOOL)
        return
    if fmt == "pdf" and scans:
        fields = {**fields, **told_scans(body, base + ext)}
    told = {**fields, "official": "NO"} if fields.get("official") is False else fields
    head = "".join(f"- **{k}:** {'; '.join(map(str, v)) if isinstance(v, list) else v}\n" for k, v in told.items() if v)
    origin = "" if fields.get("official") is False else "official "
    md = f"# {title}\n\n- **Citation URL:** {citation_url}\n- **Format:** text of the {origin}{fmt.upper()} (`{base}{ext}`)\n{head}\n---\n\n{text}\n"
    write_artifact(out, base + ".md", md, **common, source_bytes=body, extra={**fields, "format": f"markdown_from_{fmt}", "derived_from": base + ext})
