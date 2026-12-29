"""Polish acts from the API of the parliament: `fazan law pl search|text|applicable`.

Dziennik Ustaw prints a consolidated text (tekst jednolity) of an act every year or so. Its footnotes tell for each article what changed
since the consolidated text before it, by which act and from which day, and print a wording that is still to come beside today's. The
announcement in front names the changing acts and quotes their transitional rules. So the words of a day are those of the text after it
when no change of the article started since, and otherwise those of the text before it. What the notes leave open blocks.

The texts are PDFs. A raised number is told by its size: art. 22[1] is not art. 221. The newest texts print it in square brackets, and
so does this module for all of them.
"""
from __future__ import annotations

import argparse
from collections import Counter
import ctypes
from dataclasses import dataclass, field, replace
from functools import cached_property
import json
import re
from typing import Any, Iterable

from fazan import _law, applicable, pdfium
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, Stop, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note

TOOL = "law"
API = "https://api.sejm.gov.pl/eli/acts/"
PAGE = "https://isap.sejm.gov.pl/isap.nsf/DocDetails.xsp?id="
NOTE = note("Dziennik Ustaw")
FIRST = 2012  # the first year whose texts are read: older ones are scans or have two columns
NO_WORDS = "[no words on this date]"
MAX_OWN = 4
_OPEN, _CLOSE = "\ue100", "\ue101"  # around the number of a footnote
_SIGN = re.compile(f"{_OPEN}(\\d+){_CLOSE}")
_NUMBER = r"\d+[a-z]*(?:\[\d+[a-z]*\])?[a-z]*"
_ARTICLE = re.compile(rf"Art\. ?(?P<ids>{_NUMBER}(?:(?: ?[–-] ?| i |, ){_NUMBER})*)\.(?P<signs>(?:\s*{_OPEN}\d+{_CLOSE})*)(?:\s+|$)")
_UNIT = re.compile(rf"(?:§ ?{_NUMBER}|\d+[a-z]*(?:\[\d+[a-z]*\])?)\.(?P<signs>(?:\s*{_OPEN}\d+{_CLOSE})*)(?=\s|$)")
_POINT = re.compile(rf"(?:\d+[a-z]*(?:\[\w+\])?\)|[a-z]{{1,2}}\)|–|[–-] )(?:\s|{_OPEN})")
_HEADING = re.compile(r"(?:(?P<part>KSIĘGA|CZĘŚĆ|TYTUŁ|DZIAŁ|Dział)|(?P<chapter>Rozdział|ROZDZIAŁ)|(?P<section>Oddział|ODDZIAŁ)|(?P<annex>Załącznik|ZAŁĄCZNIK))\b")
_MONTHS = "stycznia lutego marca kwietnia maja czerwca lipca sierpnia września października listopada grudnia".split()
_DAY = rf"\d{{1,2}} (?:{'|'.join(_MONTHS)}) \d{{4}}"
_STARTS = re.compile(rf"w życie (?:z dniem |dnia |od dnia )({_DAY})")
_REF = re.compile(r"o któr\w+ mowa w odnośniku (\d+)")
_CHANGE = re.compile(r"ustalonym? przez|dodan[yaei]\w* przez|zmian(?:ą|ami) wprowadzon|uchylon\w* przez|przez art\.|zmienion\w* przez|oznaczeni\w+ .*przez", re.I)
_ACT_NAMED = re.compile(r"ustaw\w* z dnia (\d{1,2} \w+ (\d{4})) r\.(.*?)\(Dz\. ?U\. ?(?:z (\d{4}) r\. )?(?:Nr \d+, )?poz\. (\d+)", re.S)
_VOID = re.compile(r"utraci\w+ moc|niezgodn\w+ z|wyrok\w* Trybuna|traci moc", re.I)
_APART = re.compile(r"\bUstawa\b.{0,300}?\bw(?:chodzi|eszła|ejdzie) w życie.*?z wyjątkiem:?\s(.*)", re.S)
_RULE = re.compile(r"wchodzi w życie|przepis\w+ dotychczasow|wszczęt\w+ (?:i niezakończon\w+ )?przed dniem", re.I)
_RAISED = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ", "0123456789abcdefghijklmnoprstuvwxyz")


def _iso(day: str) -> str:
    return _law._iso_date(day)


def _day8(day: str) -> str:
    return next(iter(_law.dates_in(day)), "")


def _key(number: str) -> tuple[int, int]:
    """2025/277 in the order of the gazette."""
    year, _, position = number.rpartition("/")
    return int(year.rpartition("/")[2]), int(position)


# ---------------- the lines of a PDF ----------------


@dataclass(frozen=True)
class _Line:
    text: str
    small: bool  # set in the type of the footnotes
    sorted: bool  # False: the file has it in another order than the page


def _characters(body: bytes) -> tuple[list[list[tuple[str, float, float]]], str]:
    """(the characters of each page with their size and height, problem)."""
    import pypdfium2
    import pypdfium2.raw as raw

    with pdfium._LOCK:
        try:
            doc = pypdfium2.PdfDocument(body)
        except pypdfium2.PdfiumError as exc:
            return [], f"this PDF cannot be opened ({exc})"
        try:
            pages = []
            x, y = ctypes.c_double(), ctypes.c_double()
            for page in doc:
                words = page.get_textpage()
                held = []
                for i in range(words.count_chars()):
                    if abs(raw.FPDFText_GetCharAngle(words, i)) > 0.1:
                        continue  # a stamp across the page
                    raw.FPDFText_GetCharOrigin(words, i, x, y)
                    held.append((chr(raw.FPDFText_GetUnicode(words, i)), raw.FPDFText_GetFontSize(words, i), y.value))
                pages.append(held)
            return pages, ""
        except pypdfium2.PdfiumError as exc:
            return [], f"a page of this PDF cannot be read ({exc})"
        finally:
            doc.close()


def _lines(characters: list[tuple[str, float, float]], size: float) -> list[_Line]:
    """The lines of a page. Raised characters become "[3a]", and the sign of a footnote its number between two marks."""
    rows: list[tuple[float, list[str], Counter[bool]]] = []
    raised: list[tuple[str, float]] = []

    def put(base: float | None) -> None:
        """Gives the raised characters to the line they stand on: the one before, or the one that begins at base."""
        if not raised:
            return
        text, height = "".join(c for c, _ in raised), raised[0][1]
        if rows and 0.5 < height - rows[-1][0] < 0.8 * size:
            rows[-1][1].append(_set_raised(text))
        elif base is not None:
            rows.append((base, [_set_raised(text)], Counter()))
        raised.clear()

    broken = False
    for c, points, height in characters:
        if c in "\r\n":
            broken = True
            continue
        if c.isspace():
            if raised:
                raised.append((" ", raised[0][1]))
            elif rows:
                rows[-1][1].append(" ")
            continue
        if points < 0.72 * size:
            if raised and abs(raised[-1][1] - height) > 2:
                put(None)
            raised.append((c, height))
            broken = False
            continue
        if broken and raised and (c.isalpha() or c == "§"):  # PDFium gives the space behind a raised number as the end of a line
            raised.append((" ", raised[0][1]))
        broken = False
        put(height)
        if not rows or abs(rows[-1][0] - height) > 2:
            rows.append((height, [], Counter()))
        rows[-1][1].append(pdfium.CUT if c in "\x02\ufffe" else c)
        rows[-1][2][points < 0.95 * size] += 1
    put(None)
    out, lowest = [], float("inf")
    for height, parts, sizes in rows:
        text = " ".join("".join(parts).split())
        if text and not re.fullmatch(r"(?:Dziennik Ustaw|Poz\. \d+|[–-] ?\d+ ?[–-]|\s)+", text):
            out.append(_Line(text, sizes[True] > sizes[False], height <= lowest + 2))
            lowest = min(lowest, height)
    return out


def _set_raised(text: str) -> str:
    bare = "".join(text.split())
    space = " " * text.endswith(" ")
    if found := re.fullmatch(r"(\d+)\)(?:[IVX]+\))?", bare):
        return f"{_OPEN}{found[1]}{_CLOSE} "
    if re.fullmatch(r"(?:[a-z*]|[IVX]+)\)", bare):  # a note on the announcement
        return space
    return (bare if bare.startswith("[") else f"[{bare}]") + space


# ---------------- a text of the gazette ----------------


@dataclass(frozen=True)
class Event:
    """What a footnote tells of the words it stands at."""

    kind: str  # change, until (these words end when another change starts), ruled (a court limits them), void, told
    acts: tuple[str, ...] = ()
    starts: str = ""  # of the last change named, "" when it is not told
    days: tuple[str, ...] = ()  # of each act
    base: str = ""  # when the act itself started: this change can have a day of its own


@dataclass
class Entry:
    """An article as one text prints it."""

    ids: tuple[str, ...]
    span: tuple[str, str] | None  # "Art. 5–8. (uchylone)"
    between: tuple[str, str] | None = field(default=None, kw_only=True)  # the articles around a chapter that is repealed as a whole
    head: tuple[int, ...]  # the footnotes at its number
    above: tuple[int, ...]  # and at the headings of its chapter
    lines: list[str] = field(default_factory=list)
    sorted: bool = True
    quotes: str = ""  # "inside" a quotation of another act, or "around" one that has articles of its own

    def holds(self, number: str) -> bool:
        if self.between:
            return _order(self.between[0]) < _order(number) < _order(self.between[1])
        return number in self.ids or bool(self.span and _order(self.span[0]) <= _order(number) <= _order(self.span[1]))

    @property
    def signs(self) -> list[int]:
        return [*self.above, *self.head, *(int(n) for line in self.lines for n in _SIGN.findall(line))]


def _order(number: str) -> tuple[int, str, int, str, str]:
    a, b, c, d, e = re.fullmatch(r"(\d+)([a-z]*)(?:\[(\d+)([a-z]*)\])?([a-z]*)", number).groups(default="")
    return int(a), b, int(c or 0), d, e


@dataclass
class Text:
    """A consolidated text, or the act as it was first printed."""

    number: str  # 2025/277
    url: str
    retrieved: str
    body: bytes
    until: str  # the day whose law it shows
    entries: list[Entry]
    notes: dict[int, str]
    named: tuple[str, ...]  # the changing acts that its announcement lists
    rules: dict[str, list[str]]  # what the announcement quotes of them
    first: bool = False  # the act itself
    cuts: pdfium.Cuts = field(default_factory=pdfium.Cuts)

    @cached_property
    def events(self) -> dict[int, Event]:
        return {n: self._event(n, set()) for n in self.notes}

    def _event(self, number: int, seen: set[int]) -> Event:
        text = self.notes.get(number, "")
        if number in seen:
            return Event("told")
        if ending := re.match(r"(?:.{0,80} )?w tym brzmieniu obowiązuj\w+ do (?:dnia )?wejścia", text, re.I):
            ref = _REF.search(text, ending.end())
            other = self._event(int(ref[1]), seen | {number}) if ref else Event("change")
            return Event("until", other.acts, other.starts)
        if _VOID.search(text):
            if gone := re.match(rf"Z dniem ({_DAY})", text):
                return Event("change", ("",), _day8(gone[1]))
            return Event("ruled" if re.search(r"w zakresie|w części|w jakim", text) else "void")
        if re.match(r"Obecnie\b", text) or not _CHANGE.search(text):
            return Event("told")
        acts: list[str] = []
        starts: list[str] = []
        base = ""
        for part in re.split(r";\s*(?=(?:\w+ ){0,4}?(?:w brzmieniu|dodan|ze zmian|uchylon|przez|zmienion))", text, flags=re.I):
            days, before = [_day8(d) for d in _STARTS.findall(part)], len(acts)
            own = re.search(rf"; (?:wsz\w+|wejd\w+|wchodz\w+) w życie z dniem ({_DAY})", part)
            if named := _ACT_NAMED.search(part):
                acts.append(f"{named[4] or named[2]}/{named[5]}")
                base = days[0] if days and (len(set(days)) == 1 or own and len(set(days)) == 2) else ""
            elif ref := _REF.search(part):
                other = self._event(int(ref[1]), seen | {number})
                same = len(other.acts) == 1 or re.search(r"pierwsz|drug", part) is None and len(set(other.acts)) == 1
                acts += other.acts
                base = other.base if same else ""
                days = days or [base]
            else:
                acts.append("")
            days = [_day8(own[1])] if own else days
            starts += ["" if re.search(r"z mocą (?:obowiązującą )?od", part) or len(set(days)) != 1 else days[0]] * (len(acts) - before)
        return Event("change", tuple(acts), "" if not starts or "" in starts else max(starts), tuple(starts), base if len(acts) == 1 else "")

    def found(self, number: str) -> list[Entry]:
        return [e for e in self.entries if e.holds(number)]


def _notes_and_words(pages: list[list[_Line]]) -> tuple[list[_Line], dict[int, str]]:
    words: list[_Line] = []
    notes: dict[int, str] = {}
    last = 0
    for page in pages:
        cut = len(page)
        while cut and page[cut - 1].small:
            cut -= 1
        foot = page[cut:]
        begins = next((i for i, line in enumerate(foot) if re.match(f"{_OPEN}\\d+{_CLOSE}", line.text)), len(foot))
        if begins and not (last and not notes[last].rstrip().endswith((".", ")", ";"))):  # small type that goes on from no note is a part of the act
            words += page[:cut] + foot[:begins]
            foot = foot[begins:]
        else:
            words += page[:cut]
        for line in foot:
            if sign := re.match(f"{_OPEN}(\\d+){_CLOSE}\\s*", line.text):
                last = int(sign[1])
                notes[last] = line.text[sign.end() :]
            elif last:
                notes[last] = _joined(notes[last], line.text)
        if not foot:
            last = 0
    return words, notes


def _joined(before: str, after: str) -> str:
    return before + after if before.endswith(pdfium.CUT) else f"{before} {after}"


def _entries(lines: list[_Line]) -> list[Entry]:
    out: list[Entry] = []
    above: dict[str, tuple[int, ...]] = {}
    levels = ("part", "chapter", "section", "annex")
    now: Entry | None = None
    title = ""
    gone: Entry | None = None  # "DZIAŁ JEDENASTY / (uchylony)"
    own: Entry | None = None  # the last article that stands in no quotation
    quoting = False
    for line in lines:
        inside = quoting
        if marks := re.findall("[„”]", line.text):
            quoting = marks[-1] == "„"
        if found := _ARTICLE.match(line.text):
            ids = re.findall(_NUMBER, found["ids"])
            span = (ids[0], ids[-1]) if re.search(rf"{_NUMBER} ?[–-] ?{_NUMBER}", found["ids"]) else None
            now = Entry(tuple(ids), span, tuple(map(int, _SIGN.findall(found["signs"]))), tuple(n for signs in above.values() for n in signs), sorted=line.sorted)
            if inside:  # an act that changes others prints their articles: „Art. 72a. ... Art. 72b. ...”
                now.quotes = "inside"
                if own:
                    own.quotes = "around"
            else:
                own = now
            if gone and out and out[-1].ids:
                gone.between = (out[-1].ids[-1], ids[0])
                out.append(gone)
            gone = None
            out.append(now)
            title = ""
            if rest := line.text[found.end() :].strip():
                now.lines.append(rest)
            continue
        if head := _HEADING.match(line.text):
            level = head.lastgroup or "part"
            above = {k: v for k, v in above.items() if levels.index(k) < levels.index(level)}
            title, now = level, None
        elif now and re.match(r"Art\. ?\d", line.text):
            now.sorted = False  # an article whose number is not understood: its words would be added to this one
        if now is None:
            if title:  # a sign can stand at the number of a chapter or at its name below
                signs = tuple(map(int, _SIGN.findall(line.text)))
                if line.text.startswith("(uchylon"):  # the note says when, and is not about the articles behind it
                    gone = gone or Entry((), None, signs, (), [line.text.partition(_OPEN)[0].strip()])
                else:
                    above[title] = above.get(title, ()) + signs
            continue
        now.sorted &= line.sorted and not re.search(r"\[[^\]]*\)\]", line.text)  # a raised sign that is not understood
        if not now.lines or _UNIT.match(line.text) or _POINT.match(line.text) and not now.lines[-1].endswith(pdfium.CUT):
            now.lines.append(line.text)
        else:
            now.lines[-1] = _joined(now.lines[-1], line.text)
    return out


def _announced(words: str) -> tuple[str, tuple[str, ...], dict[str, list[str]]]:
    """(the day whose law the text shows, the changing acts it lists, what it quotes of them) of an announcement."""
    day = re.search(rf"stanu prawnego na dzień ({_DAY})", words)
    before = re.search(rf"ogłoszonych przed dniem ({_DAY})", words)
    until = _day8(day[1]) if day else ""
    if before and not day:
        until = _before(_day8(before[1]))
    first, _, second = re.split(r"(?=(?<!\d)2\. Podany w załączniku)", words, maxsplit=1)[0], "", (re.split(r"(?<!\d)2\. Podany w załączniku", words, maxsplit=1) + [""])[1]
    listed = first.partition("wprowadzonych")[2]
    named = tuple(dict.fromkeys(f"{m[4] or m[2]}/{m[5]}" for m in _ACT_NAMED.finditer(listed)))
    rules: dict[str, list[str]] = {}
    for part in re.split(r"(?=(?:^|[;:”.\s])\d+\) (?:art\.|§|odnośnik))", second):
        act = _ACT_NAMED.search(part)
        quoted = re.search(r"stanowi\w*:?\s*„(.*)”", part, re.S)
        if act and quoted:
            text = re.sub(r"\s+(?=Art\. \d+[a-z]*\. )", "\n", quoted[1])
            rules.setdefault(f"{act[4] or act[2]}/{act[5]}", []).extend(filter(None, (x.strip() for x in text.split("\n"))))
    return until, named, rules


def _before(day: str) -> str:
    from datetime import date, timedelta

    return (date.fromisoformat(_iso(day)) - timedelta(days=1)).strftime("%Y%m%d") if day else ""


def read_text(number: str, body: bytes, url: str, retrieved: str, first: bool, promulgated: str = "") -> Text:
    pages, problem = _characters(body)
    problem = problem or pdfium.damage(body)
    sizes = Counter(round(points, 1) for page in pages for c, points, _ in page if c.strip())
    if problem or not sizes or sum(sizes.values()) < 200:
        die(f"the PDF {url} cannot be read by a program: {problem or 'it holds no text (a scan?)'}. Open it", EXIT_UPSTREAM, tool=TOOL)
    size = sizes.most_common(1)[0][0]
    lines = [_lines(page, size) for page in pages]
    at = next(((p, n) for p, page in enumerate(lines) for n, line in enumerate(page) if re.match(r"Załącznik do obwieszczenia", line.text)), None)
    if not first and at is None:
        die(f"{url} is no announcement of a consolidated text in the form known here", EXIT_UPSTREAM, tool=TOOL)
    hyphens = pdfium.Hyphens(["\n".join(line.text.replace(pdfium.CUT, f"{pdfium.CUT}\n") for line in page) for page in lines])
    cuts = pdfium.Cuts()
    clean = lambda text: " ".join(cuts.plain(hyphens.settled(text)).split())  # noqa: E731
    until, named, rules = promulgated, (), {}
    if at:
        words, _ = _notes_and_words([*lines[: at[0]], lines[at[0]][: at[1]]])
        said = ""
        for line in words:
            said = _joined(said, line.text) if said else line.text
        until, named, rules = _announced(_SIGN.sub("", clean(said)))
        lines = [lines[at[0]][at[1] :], *lines[at[0] + 1 :]]
    words, notes = _notes_and_words(lines)
    entries = _entries(words)
    for e in entries:
        e.lines = [clean(x) for x in e.lines]
    if not until or not entries:
        die(f"{url} is not in the form of a Polish act known here: {'no day of its law' if not until else 'no articles'}. Open it", EXIT_UPSTREAM, tool=TOOL)
    return Text(number, url, retrieved, body, until, entries, {n: clean(x) for n, x in notes.items()}, named, rules, first, cuts)


# ---------------- an act ----------------


def _json(path: str, **params: Any) -> dict[str, Any]:
    status, body, _, url = cached_get(API + path, params=params or None, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    if status == 404:
        die(f"Dziennik Ustaw has nothing under {path.removeprefix('DU/')}. Find the act with `fazan search --in pl WORDS`", EXIT_NOT_FOUND, tool=TOOL)
    try:
        found = json.loads(body) if status == 200 else None
    except ValueError:
        found = None
    if not isinstance(found, dict):
        die(f"the parliament's API gave no answer that can be read for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return found


@dataclass
class Act:
    number: str  # 1974/141
    data: dict[str, Any]
    read: dict[str, Text] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return f"pl/{self.number}"

    @property
    def page(self) -> str:
        return PAGE + str(self.data.get("address", ""))

    @property
    def title(self) -> str:
        return " ".join(str(self.data.get("title", "")).rstrip(".").split())

    def related(self, name: str) -> dict[str, str]:
        """{number: day} of the acts that the API links under this name."""
        rows = (self.data.get("references") or {}).get(name) or []
        return {str(r.get("id", "")).removeprefix("DU/"): str(r.get("date") or "").replace("-", "") for r in rows if re.fullmatch(r"DU/\d{4}/\d+", str(r.get("id", "")))}

    @cached_property
    def starts(self) -> str:
        return str(self.data.get("entryIntoForce") or self.data.get("validFrom") or "").replace("-", "")

    @cached_property
    def ends(self) -> str:
        return str(self.data.get("repealDate") or self.data.get("expirationDate") or "").replace("-", "")

    @cached_property
    def printed(self) -> list[str]:
        """The act and its consolidated texts, the oldest first."""
        return [self.number, *sorted(self.related("Inf. o tekście jednolitym"), key=_key)]

    def readable(self, number: str) -> bool:
        return _key(number)[0] >= FIRST

    def text(self, number: str) -> Text:
        if number not in self.read:
            url = f"{API}DU/{number}/text.pdf"
            status, body, headers, _ = cached_get(url, timeout=120.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
            if status != 200 or not body.startswith(b"%PDF"):
                die(f"the parliament's API gave no PDF for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
            first = number == self.number
            self.read[number] = read_text(number, body, url, headers.get(RETRIEVED_AT, ""), first, str(self.data.get("promulgation", "")).replace("-", "") if first else "")
        return self.read[number]

    def around(self, day: str) -> tuple[Text | None, str]:
        """(the first text that shows the law of this day or a later one, else the last, the number of the one printed before it)."""
        held = self.printed
        for n, number in enumerate(held):
            last = n == len(held) - 1
            if not self.readable(number) or _key(number)[0] < int(day[:4]) and not last:
                continue
            text = self.text(number)
            if text.until >= day or last:
                return text, held[n - 1] if n else ""
        return None, held[-1]


def _act(asked: str) -> Act:
    named = recognise(asked)
    if named is None or named.source != "pl":
        die(f"{asked!r} is not a Polish act: write pl/ and its year and position in Dziennik Ustaw, such as pl/1974/141. Find it with `fazan search --in pl WORDS`", EXIT_USAGE, tool=TOOL)
    number = named.id.partition("/")[2]
    data = _json(f"DU/{number}")
    if data.get("ELI") not in (None, f"DU/{number}") or not data.get("title"):
        die(f"the parliament's API gave another act for {named.id}; try again later", EXIT_UPSTREAM, tool=TOOL)
    act = Act(number, data)
    if re.search(r"jednolitego tekstu", act.title):
        of = [i for i in act.related("Tekst jednolity dla aktu")]
        die(f"{named.id} is one consolidated text. Ask for the act itself{f': pl/{of[0]}' if of else ', with the number under which it was first printed'}, and the tool picks the text of each day", EXIT_USAGE, tool=TOOL)
    return act


# ---------------- the words of a day ----------------


@dataclass(frozen=True)
class Wording:
    state: str
    mark: str
    lines: tuple[str, ...] = ()
    text: Text | None = None
    notes: tuple[str, ...] = ()
    changes: tuple[tuple[str, str], ...] = ()  # (act, start) of the article, as far as the texts read name them
    unread: str = ""
    open: tuple[str, ...] = ()


def _unknown(why: str, text: Text | None = None, changes: Iterable[tuple[str, str]] = ()) -> Wording:
    return Wording("unknown", "CHECK: the words of this date are not proven", unread=why, text=text, changes=tuple(changes))


def _resolved(text: Text, number: str, day: str) -> tuple[list[str], str]:
    """(the article as this text gives it for a day, why that cannot be told). It drops the words that ended before the day and those still to come."""
    kept = []
    for e in text.found(number):
        if e.quotes:
            return [], f"{text.url} prints art. {number} {'in a quotation of another act' if e.quotes == 'inside' else 'around a quotation with articles of another act'}: the two cannot be told apart here"
        if not e.sorted:
            return [], f"the PDF of {text.url} has the lines of art. {number} in another order than the page"
        verdict = _stands(text, [*e.above, *e.head], day)
        if verdict is None:
            return [], f"a note in {text.url} announces another wording of art. {number} without a day that can be read"
        if verdict:
            kept.append(e)
    if len(kept) > 1:
        return [], f"{text.url} prints art. {number} {len(kept)} times"
    if not kept:
        return [], ""
    out: list[str] = []
    keep = True
    for line in kept[0].lines:
        rest = _SIGN.findall(line)
        if unit := _UNIT.match(line):
            signs = _SIGN.findall(unit["signs"])
            verdict = _stands(text, map(int, signs), day)
            if verdict is None:
                return [], f"a note in {text.url} announces another wording of a part of art. {number} without a day that can be read"
            keep, rest = verdict, _SIGN.findall(line[unit.end() :])
        for n in map(int, rest):
            if keep and (text.events.get(n, Event("told")).kind == "until" or _later(text, n)):
                return [], f"{text.url} prints words of art. {number} that end or start later, inside a paragraph (footnote {n}): they cannot be told apart here"
        if keep:
            out.append(re.sub(r"\s+([,.;:)])", r"\1", " ".join(_SIGN.sub(" ", line).split())))
    return out, ""


def _later(text: Text, n: int) -> bool:
    """Whether a footnote tells of a change that had not started when the text was made."""
    e = text.events.get(n)
    return bool(e and e.kind == "change" and e.starts > text.until)


def _stands(text: Text, signs: Iterable[int], day: str) -> bool | None:
    """Whether words with these footnotes are the law on a day. None: a day is missing."""
    for n in signs:
        e = text.events.get(n)
        if e is None or e.kind not in ("until", "change"):
            continue
        if e.kind == "until":
            if not e.starts:
                return None
            if day >= e.starts:
                return False
        elif _later(text, n) and day < e.starts:
            return False
        elif not e.starts and re.search("wejdzie", text.notes[n]):
            return None
    return True


def _changes(text: Text, number: str) -> list[tuple[str, str]]:
    return list(dict.fromkeys((act, day) for entry in text.found(number) for n in entry.signs if (e := text.events.get(n)) and e.kind == "change" for act, day in zip(e.acts or ("",), e.days or (e.starts,))))


def _plain(lines: Iterable[str]) -> str:
    # The editors bring the places of other acts in the gazette up to date without a note.
    return re.sub(r"[\W_]+", "", re.sub(r"\(Dz\. ?U\.[^()]*(?:\([^()]*\)[^()]*)*\)", "", " ".join(lines))).lower()


def _announced_starts(act: Act, number: str, texts: Iterable[Text]) -> list[tuple[str, str, str]]:
    """(act, day, the day the API gives for the act) of the changes that a text prints before they start, and that no later text repeats."""
    api, out = act.related("Akty zmieniające"), []
    texts = list(texts)
    for text in texts:
        for entry in text.found(number):
            for e in (text.events.get(n) for n in entry.signs):
                for name, start in zip(e.acts, e.days or (e.starts,) * len(e.acts)) if e and e.kind in ("change", "until") else ():
                    if start > text.until and not any(t.until >= start and (name, start) in _changes(t, number) for t in texts):
                        out.append((name, start, api.get(name, "")))
    return list(dict.fromkeys(out))


def _exceptions(text: Text) -> list[str]:
    """What a text says of the parts of its act that start on other days than the act."""
    said = [" ".join(_SIGN.sub(" ", " ".join(e.lines)).split()) for e in text.entries if not e.quotes]
    out: list[str] = []
    for x in (*said, *text.notes.values()):
        starts = ""
        for part in reversed(m[1].partition(", na podstawie")[0].split(";") if (m := _APART.search(x)) else []):
            starts = part if "życie" in part else starts
            out.append(part if part == starts else f"{part};{starts}")  # "1) art. 5; 2) art. 7, które wchodzą w życie z dniem ..."
    return list(dict.fromkeys(out))


def _named(part: str, number: str) -> bool:
    if re.search(r"(?:przepis\w+|z wyjątkiem|^) ?(?:\w+ )?(?:rozdział|dział|oddział|tytuł|częś)", part, re.I):
        return True  # a whole chapter: which articles stand in it is not looked up
    for listed in re.findall(rf"art\. ?({_NUMBER}(?:(?: ?[–-] ?| i |, | oraz ){_NUMBER})*)", part):
        for first, last in re.findall(rf"({_NUMBER})(?: ?[–-] ?({_NUMBER}))?", listed):
            if _order(first) <= _order(number) <= _order(last or first):
                return True
    return False


def _between(part: str, begins: str) -> tuple[str, str]:
    """The days on which it is not certain that a part had started which begins on another day than its act: from the first to the one before the second."""
    days = _law.dates_in(part)
    if re.search(r"po upływie|po up\w+|od dnia", part) and not days:
        return "", str(int(begins) + 50000)
    return min([begins, *days]) if days else "", max([begins, *days])


def _started_apart(act: Act, number: str, day: str) -> tuple[str, str]:
    """(why it is not certain that the whole article had started on a day, the day by which it had when that is not the start of the act)."""
    if not act.starts or day >= str(int(act.starts) + 50000) or day < str(act.data.get("promulgation", "")).replace("-", ""):
        return "", ""
    act.around(day)
    said = {part: act.id for text in act.read.values() for part in _exceptions(text)}
    if any(re.search(r"wchodzi w życie w terminie\W*\d* ?(?:i na zasadach )?określon", " ".join(e.lines)) for text in act.read.values() for e in text.entries):
        for n in act.related("Przepisy wprowadzające"):  # "Ustawa wchodzi w życie w terminie określonym w ustawie – Przepisy wprowadzające"
            if act.readable(n):
                said |= {part: f"pl/{n}" for part in _exceptions(Act(n, {"promulgation": "19000101"}).text(n))}
    last = ""
    for part, where in said.items():
        if _named(part, number):
            low, high = _between(part, act.starts)
            if low <= day < high:
                return f"art. {number} of {act.id}, or a part of it, starts on another day than the act, and the texts print it without saying so. {where} says: “{part.strip()[:300]}”. Read which part had started on {_iso(day)}", ""
            last = max(last, high)
    return "", last


def wording(act: Act, number: str, day: str) -> Wording:
    """The words of a day. A start that a text announced can have been put off since: art. 38a of pl/2014/827 was."""
    found = _wording(act, number, day)
    if not found.unread and found.state != "not_in_force":
        apart, last = _started_apart(act, number, day)
        if apart:
            return _unknown(apart, found.text, found.changes)
        if (since := re.search(r"since (\d{8})$", found.mark)) and since[1] < last:
            found = replace(found, mark=f"text of the act since {last}")
    if found.text is None or found.unread:
        return found
    for name, start, known in _announced_starts(act, number, act.read.values()):
        first, last = min(start, known or start), max(start, known or "99999999")
        said = f"{_acts([name])} was printed with {_iso(start)} as the start of its change of art. {number}"
        if start == known:
            if day >= start:
                found = replace(found, open=(*found.open, f"{said}, and no later text repeats that day: see whether another act put it off"))
        elif first <= day < last:
            return _unknown(f"{said}, and the parliament's API gives {_iso(known) if known else 'no day'} for that act: the start may have been put off. Read the act and those that changed it", found.text, found.changes)
        else:
            mark = re.sub(rf"^in force since {start}$", f"text of the act since {last}", found.mark)
            found = replace(found, mark=mark, open=(*found.open, f"{said}, and the parliament's API gives {_iso(known) if known else 'no day'} for that act: the start may have been put off"))
    return found


def _wording(act: Act, number: str, day: str) -> Wording:
    if act.starts and day < act.starts:
        return Wording("not_yet_in_force", f"NOT YET IN FORCE on this date: the act started on {act.starts}")
    if act.ends and day >= act.ends:
        return Wording("not_in_force", f"NOT IN FORCE on this date: the act ended on {act.ends}")
    if not act.starts:
        return _unknown(f"the parliament's API gives no day on which {act.id} started")
    if str(act.data.get("inForce", "")) == "NOT_IN_FORCE" and not act.ends:
        return _unknown(f"the parliament's API says that {act.id} is no longer in force, and gives no day. See {act.page}")
    text, before = act.around(day)
    if text is None:
        return _unknown(f"{act.id} has no text since {FIRST} that a program can read, the last one is of {before.partition('/')[0]}: open {act.page}")
    changes = _changes(text, number)
    if before and act.readable(before):
        # A change that was printed in the text before, and started after it, has no note in this one.
        old = act.text(before)
        changes += [c for c in _changes(old, number) if (not c[1] or c[1] > old.until) and c not in changes]
    kinds = {text.events[n].kind for e in text.found(number) for n in e.signs if n in text.events}
    lost = [n for e in text.found(number) for line in e.lines if not re.search(r"\((?:uchylon|utraci|skreślon)", line) for n in map(int, _SIGN.findall(line)) if re.match("Z dniem", text.notes.get(n, ""))]
    if "void" in kinds or lost:
        return _unknown(f"a note under art. {number} in {text.url} tells of a judgment or of words that lost their force: read it there", text, changes)
    told: list[str] = []
    if "ruled" in kinds:
        told.append(f"a judgment limits art. {number}, and its words stay as they are: read the notes under it and say what the judgment changes for your case")
    if day > text.until:  # the last text: an act printed after it can have changed the article
        missing = _missing(act, text, day)
        if missing:
            return _unknown(f"since the last consolidated text, which shows the law of {_iso(text.until)}, these acts changed {act.id}, and no text tells which articles: {missing}. Read them", text, changes)
        if judged := [a for a in act.related("Orzeczenie TK") if _key(a) > _key(text.number) and a[:4] <= day[:4]]:
            return _unknown(f"judgments of the Constitutional Tribunal on {act.id} were printed since the last consolidated text, and no text tells which articles lost their force: {_acts(judged)}. Read them", text, changes)
        if early := _early(act, text, day):
            return _unknown(early, text, changes)
        if waiting := _missing(act, text, "99999999"):
            told.append(f"acts that change {act.id} have been printed and start later, or parts of them may have started: {waiting}")
    elif late := [c for c in changes if not c[1] or c[1] > day and c[1] <= text.until]:
        return _older(act, text, before, number, day, changes, late, told)
    elif before and act.readable(before):
        was, why = _resolved(old, number, text.until)
        now, _ = _resolved(text, number, text.until)
        if not changes and (why or _plain(was) != _plain(now)):
            return _unknown(f"art. {number} is not the same in {old.url} and {text.url}, and no note tells since when. Compare them", text, changes)
        if unnamed := [a for a in text.named if a not in {x for e in text.events.values() for x in e.acts}] if changes else []:
            told.append(f"{text.url} lists changing acts that none of its notes names: {_acts(unnamed)}. See whether they are about art. {number}")
    elif before:
        since = str(_json(f"DU/{before}").get("promulgation", "")).replace("-", "")
        told.append(f"the consolidated text of {_iso(since) if since else before} cannot be read by a program: a change that it announced for a later day would not be seen here. Look at {API}DU/{before}/text.pdf")
        if not since or day < since:
            return _unknown(f"the texts of {act.id} since {FIRST} do not reach back to {_iso(day)}: the one before {text.url} is {API}DU/{before}/text.pdf, which a program cannot read", text, changes)
        if unnamed := [a for a in text.named if a not in {x for e in text.events.values() for x in e.acts}]:
            told.append(f"{text.url} lists changing acts that none of its notes names: {_acts(unnamed)}. See whether they are about art. {number}")
    return _shown(act, text, number, day, changes, told, before)


def _older(act: Act, text: Text, before: str, number: str, day: str, changes: list[tuple[str, str]], late: list[tuple[str, str]], told: list[str]) -> Wording:
    """The words before a change: those of the text before, when nothing else changed the article between the two."""
    named = _acts([f"{a} from {_iso(d)}" if d else a for a, d in late])
    if not before or not act.readable(before):
        return _unknown(f"art. {number} was changed after {_iso(day)} ({named}), and no older text that a program can read shows the words before", text, changes)
    if any(not d for _, d in late):
        return _unknown(f"a note under art. {number} in {text.url} gives no single day for its change ({named})", text, changes)
    old = act.text(before)
    early = [a for a, d in changes if (a, d) not in late and a not in old.named]
    if early and day > old.until:
        return _unknown(f"art. {number} was changed more than once between {_iso(old.until)} and {_iso(text.until)}: the words between the changes ({_acts(early)}, then {named}) stand in no consolidated text. Read these acts", text, changes)
    first = _changes(old, number)
    return _shown(act, old, number, day, [*first, *changes], told, "")


def _shown(act: Act, text: Text, number: str, day: str, changes: list[tuple[str, str]], told: list[str], before: str) -> Wording:
    lines, why = _resolved(text, number, day)
    if why:
        return _unknown(why, text, changes)
    entries = text.found(number)
    notes = tuple(f"footnote {n}: {text.notes[n]}" for n in dict.fromkeys(n for e in entries for n in e.signs) if n in text.notes)
    missing = [n for e in entries for n in e.signs if n not in text.notes]
    if missing:
        return _unknown(f"footnote {missing[0]} at art. {number} in {text.url} was not found: read the page", text, changes)
    if not lines:
        later = [d for _, d in _changes(text, number) if d > day]
        return Wording("not_yet_in_force" if later else "not_in_force", f"NOT YET IN FORCE on this date: the article starts on {min(later)}" if later else "NOT IN FORCE on this date: the act has no such article in the text of this date", text=text, notes=notes, changes=tuple(changes), open=tuple(told))
    known = sorted(d for _, d in changes if d and d <= day)
    if known:
        mark = f"in force since {known[-1]}"
    elif text.first:
        mark = f"in force since {act.starts}"
    else:
        # Nothing changed it between the text before this one and this one.
        earlier = act.read[before].until if before in act.read else ""
        mark = f"text of the act since {max(earlier, act.starts)}" if earlier and earlier <= day else f"text of the act on {day}"
    if len(lines) == 1 and re.fullmatch(r"\(uchylon\w+\)\.?", lines[0]):
        return Wording("not_in_force", "NOT IN FORCE on this date: repealed", (lines[0],), text, notes, tuple(changes), open=tuple(told))
    return Wording("in_force", mark, tuple(lines), text, notes, tuple(changes), open=tuple(told))


def _early(act: Act, text: Text, day: str) -> str:
    """Why an act that starts later may already have changed this one: "z wyjątkiem art. 1 pkt 6, który wchodzi w życie z dniem następującym po dniu ogłoszenia"."""
    made = re.search(r"z dnia (\d{1,2} \w+ \d{4})", act.title)
    for n in _after(act, text):
        if n[:4] > day[:4] or not act.readable(n):
            continue
        try:
            change = _act(f"pl/{n}")
            held = change.text(n)
        except Stop as stop:
            return f"{_acts([n])} changes {act.id}, and what it says of its start could not be read: {stop.reason}"
        printed = str(change.data.get("promulgation", "")).replace("-", "")
        if not change.starts or day < printed or day >= change.starts:
            continue
        mine = [i for e in held.entries if e.quotes != "inside" and made and re.match(rf"W ustawie z dnia {made[1]}\b", " ".join(e.lines)) for i in e.ids]
        for part in _exceptions(held):
            low, high = _between(part, change.starts)
            if max(low, printed) <= day < high and (not mine or any(_named(part, i) for i in mine)):
                return f"{_acts([n])} changes {act.id} from {_iso(change.starts)}, and a part of it can have started before: “{part.strip()[:300]}”. No text tells which articles. Read it"
    return ""


def _after(act: Act, text: Text) -> list[str]:
    """The acts that changed it after the last text."""
    held = act.printed
    before = held[held.index(text.number) - 1] if text.number != act.number else ""
    after = [a for a in act.related("Akty zmieniające") if a not in text.named and _key(a) > (_key(before) if before else _key(act.number))]
    if not text.first:  # those between the two texts are listed in the announcement, unless the source counts them among the changes by mistake
        after = [a for a in after if _key(a) > _key(text.number) or act.related("Akty zmieniające")[a] >= text.until]
    return after


def _missing(act: Act, text: Text, day: str) -> str:
    """Those of them that had started by then."""
    after, days = _after(act, text), act.related("Akty zmieniające")
    return _acts([f"{a} from {_iso(days[a])}" if days[a] else a for a in sorted(after, key=_key) if not days[a] or days[a] <= day])


def _acts(names: Iterable[str]) -> str:
    listed = [f"Dz. U. {n.partition(' ')[0].replace('/', ' poz. ')}{f' {rest}' if (rest := n.partition(' ')[2]) else ''}" if n else "an act that is not named" for n in names]
    return ", ".join(listed[:8]) + (f" and {len(listed) - 8} more" if len(listed) > 8 else "")


def _printed(number: str, w: Wording) -> str:
    words = w.lines if w.state == "in_force" else (*w.lines, "" if w.lines else "[not known]" if w.unread else NO_WORDS)
    return "\n".join([heading(f"{_pid(number)} — {_label(number)}", [w.mark]), *(w.text.cuts.shown(x) if w.text else x for x in words if x), *([""] if w.notes else []), *(NOTE + n for n in w.notes)])


def _pid(number: str) -> str:
    return "art" + number.replace("[", "-").replace("]", "")


def _label(number: str) -> str:
    return f"Art. {number.replace('[', '(').replace(']', ')')}"


def asked_number(article: str) -> str:
    """"Art. 22¹a § 2" and "22(1a)" as "22[1a]"."""
    said = re.sub(r"([⁰¹²³⁴⁵⁶⁷⁸⁹ᵃ-ᶻⁱⁿ]+)", lambda m: f"[{m[1].translate(_RAISED)}]", " ".join(article.split()))
    found = re.fullmatch(r"(?:art(?:ykuł|\.)? ?)?(\d+[a-z]*)(?: ?[\[(^] ?(\d+[a-z]*)[\])]?)?([a-z]*)\.?(?:[ ,]+(?:§|ust|pkt|lit|zd).*)?", said, re.I)
    if not found:
        die(f"{article!r} is not an article: write 22, 22a, or \"22(1)\" for a raised number", EXIT_USAGE, tool=TOOL)
    return (found[1] + (f"[{found[2]}]" if found[2] else "") + found[3]).lower()


def _absent(act: Act, number: str, found: Iterable[Wording]) -> None:
    found = list(found)
    if any(w.lines or w.unread or w.changes for w in found) or not any(w.text for w in found):
        return
    last = act.text(act.printed[-1]) if act.readable(act.printed[-1]) else None
    if last and last.found(number):
        return  # it came later
    near = ""
    if number.isdigit() and last:
        near = next((f" It has {_label(f'{number[:n]}[{number[n:]}]')}: ask with \"{number[:n]}({number[n:]})\"." for n in range(1, len(number)) if last.found(f"{number[:n]}[{number[n:]}]")), "")
    die(f"{act.id} ({act.title}) has no {_label(number)} in the texts of these dates.{near} See {act.page}", EXIT_NOT_FOUND, tool=TOOL)


# ---------------- commands ----------------


def _past(day: str) -> None:
    if day > _law._today8():
        die(f"{_iso(day)} is still to come: nobody can say yet what the law will be", EXIT_USAGE, tool=TOOL)


def _rulings(act: Act, since: str) -> dict[str, bool]:
    late = [a for a in sorted(act.related("Orzeczenie TK"), key=_key) if _key(a)[0] >= int(since[:4])]
    return {f"judgments of the Constitutional Tribunal are linked to {act.id} since {since[:4]}, and it was not looked up which articles they are about: {_acts(late)}": False} if late else {}


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    act = _act(a.id)
    if not a.article:
        die(f"which article? For example `fazan compare {act.id} 25`", EXIT_USAGE, tool=TOOL)
    number = asked_number(a.article)
    _past(max(days.values()))
    found = {day: wording(act, number, day) for day in sorted(set(days.values()))}
    _absent(act, number, found.values())
    first, last = min(found), max(found)
    body: list[str] = []
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(_printed(number, w), []).append(day)
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name, d in days.items() if d == day), "", words, ""]
    gaps: dict[str, bool] = {w.unread: True for w in found.values() if w.unread} | {told: False for w in found.values() for told in w.open} | _rulings(act, first)
    recent = str(int(first) - applicable.RECENT)
    changes = {a: d for w in found.values() for a, d in w.changes if a}
    near = [a for a, d in sorted(changes.items(), key=lambda c: c[1], reverse=True) if not d or recent < d <= last]
    texts = list({t.number: t for t in act.read.values()}.values())
    rules: dict[str, list[str]] = {}
    for one in near:
        held = list({line: t.cuts.shown(line) for t in texts for line in t.rules.get(one, [])}.values())
        if held:
            rules[f"pl/{one}"] = [heading(f"rules-{one.replace('/', '-')} — Dz. U. {one.replace('/', ' poz. ')}, final provisions as the consolidated text quotes them", []), *held]
        else:
            gaps[f"the final provisions of Dz. U. {one.replace('/', ' poz. ')}, which changed the article{f' from {_iso(changes[one])}' if changes[one] else ''}, are not quoted in the texts read: open {API}DU/{one}/text.pdf and look for a rule on older cases"] = False
    newest = next((w.text for w in reversed(found.values()) if w.text), None)
    if newest and act.starts > recent:
        own = [e for e in newest.entries if not e.holds(number) and any(_RULE.search(x) for x in e.lines)][-MAX_OWN:]
        if own:
            rules[act.id] = [x for e in own for x in (heading(f"{_pid(e.ids[0])} — {_label(e.ids[0])}", []), *(newest.cuts.shown(" ".join(_SIGN.sub(" ", line).split())) for line in e.lines), "")]
    later = any(first < d for held in rules.values() for d in applicable.rule_dates(" ".join(held[1:])))
    shown = found[last].text or newest
    return applicable.Comparison(
        act=act.id,
        article=_label(number),
        title=f"{act.title}, {_label(number)}",
        body=[*body, RULES, "", *(line for one, held in rules.items() for line in (f"## {one}", "", *held, ""))],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({(w.state, w.lines) for w in found.values()}) > 1 or later,
        changing_acts=[{"id": one, "rules": sum(x.startswith("### ") for x in held)} for one, held in rules.items()],
        gaps=gaps,
        source_url=shown.url if shown else f"{API}DU/{act.number}",
        citation_url=act.page,
        recent=list(rules),
        own={"official": True},
    )


def cmd_search(a: argparse.Namespace) -> None:
    words = " ".join(a.query.split())
    if not re.search(r"\w", words):
        die("write one or more words of the title", EXIT_USAGE, tool=TOOL)
    rows = _json("search", title=words, publisher="DU", type="Ustawa", limit=200).get("items")
    if not isinstance(rows, list):
        die("the parliament's API gave no list of acts; try again later", EXIT_UPSTREAM, tool=TOOL)
    changes = lambda title: bool(re.search(r"o zmianie|zmieniając|przepisy wprowadzające|o uchyleniu", title, re.I))  # noqa: E731
    rows = [r for r in rows if re.fullmatch(r"DU/\d{4}/\d+", str(r.get("ELI", "")))]
    rows.sort(key=lambda r: (changes(r["title"]), str(r.get("status", "")) not in ("akt posiada tekst jednolity", "obowiązujący"), len(r["title"])))
    if not rows:
        die(f"no Polish act has {words!r} in its title. The words must stand as the title has them, with their endings", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        old = str(r.get("status", "")) not in ("akt posiada tekst jednolity", "obowiązujący")
        emit({"id": f"pl/{r['ELI'].removeprefix('DU/')}", "title": " ".join(r["title"].split()), "citation_url": PAGE + str(r.get("address", "")), **({"vigencia_agotada": "S"} if old else {})})


def cmd_text(a: argparse.Namespace) -> None:
    act = _act(a.id)
    day = _law._check_date8(a.as_of, "--as-of") or _law._today8()
    _past(day)
    if a.article:
        numbers = [asked_number(a.article)]
    else:
        text, _ = act.around(day)
        if text is None:
            die(f"{act.id} has no text since {FIRST} that a program can read: open {act.page}", EXIT_UPSTREAM, tool=TOOL)
        numbers = list(dict.fromkeys(i for e in text.entries if e.quotes != "inside" for i in e.ids[:1]))
    found = {n: wording(act, n, day) for n in numbers}
    _absent(act, numbers[0], found.values())
    unread = [w.unread for w in found.values() if w.unread]
    if len(unread) == len(found):
        die(unread[0], EXIT_UPSTREAM, tool=TOOL)
    gaps = [*dict.fromkeys(told for w in found.values() for told in w.open), *_rulings(act, day)]
    if unread:
        gaps.append(f"{len(unread)} of the {len(found)} articles have no words here, because they are not proven for that day. Ask for one with --article to see why")
    states = [w.state for w in found.values()]
    state = "in_force" if "in_force" in states else next(s for s in states if s != "unknown")
    for told in (*gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {act.id}: {told}", tool=TOOL)
    text = next((w.text for w in found.values() if w.text), None)
    label = _label(numbers[0]) if a.article else ""
    head = [f"# {act.title}{f', {label}' if label else ''}", "", f"- **Act:** `{act.id}`", f"- **Citation URL:** {act.page}", f"- **Text of:** {_iso(day)}", f"- **Source:** {_law.CREDITS['pl']}", *([f"- **Consolidated text:** {text.url}"] if text else []), *(f"- **WARNING:** {g}" for g in gaps)]
    write_artifact(
        a.out,
        safe_filename(f"{act.id}{f'_{_pid(numbers[0])}' if label else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(_printed(n, w) for n, w in found.items())]) + "\n",
        kind="law",
        source_url=text.url if text else f"{API}DU/{act.number}",
        retrieved_at=text.retrieved if text else None,
        source_bytes=text.body if text else None,
        citation_url=act.page,
        version_or_as_of=day,
        extra={"id": act.id, "jurisdiction": "pl", "official": True, "article": label or None, "act_status": state, "gaps": gaps, "unmerged_changes": []},
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("pl", help="Polish acts from the parliament's API, each article as it stood on a day").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find an act by the words of its title, with their endings")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="An article, or a whole act, as it stood on a day")
    p.add_argument("id", help='pl/1974/141, "Dz.U. 1974 nr 24 poz. 141", or the address of the act')
    p.add_argument("--article", help='25, 67a, or "22(1a)" for a raised number')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the final provisions of the acts that changed the article", comparison)
    p.add_argument("id")
    p.add_argument("--article")
