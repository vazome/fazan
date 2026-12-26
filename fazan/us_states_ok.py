"""Oklahoma: the statutes as the legislature shows them today, one file for a whole title, with a history that gives most acts their first day.

The file is RTF, up to 10 MB. Only its text is taken: pictures, fields and embedded objects are left out, and nothing in it is run.
The words can be ahead of today, since an act is worked in when it is passed: the history then names a day still to come, and nothing
is proven. Two acts of one session can each leave a text with the same number: both are law, and each is told with its own history.
"""
from __future__ import annotations

from dataclasses import replace
import re
from typing import Any

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, fetch, flat, unknown
from fazan.us_states_notes import Text, earliest, fits, prove
from fazan.us_states_table import State

SITE = "https://www.oklegislature.gov/"
LIST = f"{SITE}osStatuesTitle.html"
_DAY = r"[A-Z][a-z]+\.? ?\d{1,2}, ?\d{4}"
_ACT = re.compile(
    r"\bLaws (?P<year>\d{4})(?:-\d\d)?,?(?: (?P<extra>\d)(?:st|nd|rd|d|th) Ex(?:\.|traordinary) ?Sess(?:\.|ion),?)? (?:c[.,] ?|ch\. ?|Chapter |(?P<paged>p\. ?))(?P<number>\d+)(?P<rest>(?:(?!\bLaws \d{4}\b)[^;])*)", re.I
)
_REVISED = re.compile(r"\bR\. ?L\. ?1910, § ?(\d+)")
_EFF = re.compile(rf"\b(?:eff|operative|effective)\.? (?P<day>{_DAY})", re.I)
_HISTORY = re.compile(r"^(?:(?:Added|Amended|Renumbered)\b.{0,60}?\bby Laws \d{4}|Laws \d{4}\b|R\. ?L\. ?1910)", re.I)
_NOTE = re.compile(r"^NOTES?:")
_GONE = re.compile(r"^(?:Unconstitutional\b.*|(?:Repealed|Renumbered|Expired|Omitted|Superseded|Reserved|Blank|Terminated|Deleted)\b.*)", re.I)
_TWIN = re.compile(rf"\bLaws (?P<made>\d{{4}}),[^.;]*?c\. ?(?P<number>\d+)(?:, § ?[\w.-]+)? repealed by Laws (?P<ended>\d{{4}}),[^;]*?§ ?[\w-]+(?:, (?:emerg\. )?eff\. (?P<day>{_DAY}))?")
_MOVED = re.compile(rf"\beffective date (?:of|for) Laws (?P<year>\d{{4}}),[^.;]*?c\. ?(?P<number>\d+)[^.;]*?(?:\bto (?P<day>{_DAY}))?(?=[.;]|$)", re.I)

# ---------------- the text of an RTF file ----------------

_TOKEN = re.compile(r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|[\r\n]+|([^\\{}\r\n]+)")
_SIGNS = {"par": "\n", "line": "\n", "sect": "\n", "page": "\n", "row": "\n", "tab": "\t", "cell": " | ", "endash": "–", "emdash": "—", "lquote": "‘", "rquote": "’", "ldblquote": "“", "rdblquote": "”", "bullet": "•", "emspace": " ", "enspace": " "}
_HIDDEN = {
    "fonttbl", "colortbl", "stylesheet", "info", "object", "objdata", "fldinst", "header", "headerf", "headerl", "headerr", "footer", "footerf", "footerl", "footerr", "filetbl", "revtbl", "bkmkstart", "bkmkend", "listtable", "listoverridetable",
}


def rtf_text(body: bytes) -> str:
    """The text of an RTF file, a line for each paragraph. A picture leaves a mark. "" when the file is not whole."""
    text = body.decode("latin-1")
    out: list[str] = []
    groups: list[tuple[bool, int]] = []
    hidden, spare, drop = False, 1, 0  # spare: signs behind a \u for programs that do not know it
    for m in _TOKEN.finditer(text):
        word, number, code, sign, brace, plain = m.groups()
        if brace == "{":
            groups.append((hidden, spare))
        elif brace == "}":
            if not groups:
                return ""
            hidden, spare = groups.pop()
            drop = 0
        elif word == "pict" and not hidden:
            out.append("[IMAGE: see the page]")
            hidden = True
        elif sign == "*" or word in _HIDDEN:
            hidden = True
        elif word == "uc":
            spare = int(number or 1)
        elif hidden:
            continue
        elif word == "u" and number:
            out.append(chr(int(number) % 65536))
            drop = spare
        elif word in _SIGNS:
            out.append(_SIGNS[word])
        elif code:
            if drop:
                drop -= 1
            else:
                out.append(bytes([int(code, 16)]).decode("cp1252", "replace"))
        elif sign in ("~", "_", "{", "}", "\\", "\r", "\n"):
            out.append({"~": " ", "_": "-", "\r": "\n"}.get(sign, sign))
        elif plain:
            out.append(plain[drop:])
            drop = max(0, drop - len(plain))
    return "" if groups or not text.startswith("{\\rtf") else "".join(out)


# ---------------- one section ----------------


def changes(history: str, notes: tuple[str, ...] = ()) -> list[Change]:
    """The acts in a history such as "Added by Laws 1965, c. 371, § 2, eff. July 1, 1965.  Amended by Laws 1997, c. 133, § 4"."""
    moved = {(m["year"], m["number"]): m["day"] for n in notes for m in _MOVED.finditer(n)}
    out = {f"revised-laws-1910-{n}": Change(f"Revised Laws 1910, § {n}", f"revised-laws-1910-{n}", "1910", "", "") for n in _REVISED.findall(history)}
    for m in _ACT.finditer(history):
        year, number, extra = m["year"], m["number"], m["extra"]
        days = [d for told in _EFF.findall(m["rest"]) for d in us_dates(re.sub(r"\.(?=\d)", ". ", told))]
        if (year, number) in moved:  # a later act gave it another day
            days = us_dates(moved[year, number] or "")
        place = "p" if m["paged"] else "c"
        key = f"laws-{year}{f'-{extra}ex' if extra else ''}-{place if m['paged'] else ''}{number}"
        out[key] = Change(f"Laws {year}{f', special session {extra}' if extra else ''}, {place}. {number}", key, year, max(days, default=""), "")
    return sorted(out.values(), key=lambda c: c.made)


def unclear(history: str) -> list[tuple[str, str]]:
    """(year, words) of each part of a history that names an act or its first day in a way not read here."""
    read = {m.start(): m for m in _ACT.finditer(history)}
    out = [(m[1], history[m.start() : m.start() + 80]) for m in re.finditer(r"\bLaws (\d{4})", history, re.I) if m.start() not in read]
    return out + [(m["year"], flat(m[0])[:200]) for m in read.values() if re.search(r"\b(?:eff|effective|operative|conting\w+|upon)\b", m["rest"], re.I) and not _EFF.search(m["rest"])]


def settled(c: Change, day: str) -> bool:
    """Whether an act for which the history gives no day had started for certain. By article V, sections 26 and 58, of the constitution
    a session ends on the last Friday of May at the latest and an act starts 90 days after it, unless it names another day. A
    special session can last until the next elections."""
    return bool(c.starts) or day >= (f"{int(c.made) + 2}0301" if "ex" in c.key else f"{c.made}0901")


class Section(Reader):
    updated = ""  # the day of the last update of all titles
    _at = LIST

    @property
    def link(self) -> str:
        return f"{SITE}OK_Statutes/CompleteTitles/os{self.act}.pdf"

    def _titles(self) -> dict[str, tuple[str, str]]:
        """{number: (its name, the address of its file)}."""
        page = fetch(self.state, LIST)
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        told = re.search(r"last updated on ([A-Z][a-z]+ \d{1,2})(?:st|nd|rd|th)?, (\d{4})", flat(root.text_content())) if root is not None else None
        files = [m for a in root.xpath("//a[@href]") if (m := re.search(r"/CompleteTitles/os(\d+[A-Z]?)\.(?:rtf|pdf)$", a.get("href"), re.I))] if root is not None else []
        if told is None or not files:
            self.broken(page, "no list of the titles")
        self.updated = us_dates(f"{told[1]}, {told[2]}")[0]
        names = dict(re.findall(r"\b(\d{1,2}[A-Z]?)\. ([A-Z][^()]*?)\.? \(", flat(" ".join(root.itertext()))))
        return {m[1].upper(): (names.get(m[1].upper(), ""), f"{SITE}OK_Statutes/CompleteTitles/os{m[1]}.rtf") for m in files}

    def _parts(self, address: str) -> tuple[list[tuple[str, str, str]], Page]:
        """(number, the mark of one of two texts, what stands behind it) of each section of the title, without the list in front."""
        page = fetch(self.state, address)
        text = rtf_text(page.body) if page.status == 200 else ""
        heads = list(re.finditer(rf"^§\s*{self.act}-(\d[\w.:-]*?)(v\d+)?\.(?=\s|$)", text, re.M | re.I))
        parts = [(m[1], m[2] or "", text[m.end() : end]) for m, end in zip(heads, [*(m.start() for m in heads[1:]), len(text)])]
        parts = [p for p in parts if not re.search(r"\t\d+\s*$", p[2].strip("\n").partition("\n")[0])]  # with a page number: the list
        if not parts:
            self.broken(page, "no sections")
        return parts, page

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        titles = self._titles()
        if self.act not in titles:
            die(f"Oklahoma has no title {self.act}: the titles are {', '.join(titles)}", EXIT_NOT_FOUND, tool=TOOL)
        parts, page = self._parts(titles[self.act][1])
        mine = [p for p in parts if p[0].upper() == self.section.upper()]
        if not mine:
            self.missing()
        self.section = mine[0][0]
        texts = [(mark, *self._version(words, page)) for _, mark, words in mine if not re.match(r"\s*See the following versions", words)]
        texts = [(mark or (str(n) if n > 1 else ""), *rest) for n, (mark, *rest) in enumerate(texts, 1)]
        if not texts:
            self.broken(page, "a section without its text")
        over = [self._over(n, texts) for n in range(len(texts))]
        last = frozenset(max(acts, key=lambda c: c.about).key for _, _, acts, *_ in texts if acts)
        out = {}
        for day in days:
            # A text that was merged into another one, or repealed for it, stays in the file. Until then it was the law, and not the other.
            held = [n for n, (until, _) in enumerate(over) if not until or day < until]
            held = [n for n in held if not any(over[old][1] == n for old in held)]
            out[day] = [self._on(day, *texts[n], others=last) for n in held]
        return out

    @staticmethod
    def _over(n: int, texts: list[Any]) -> tuple[str, int]:
        """(the day on which another text of the file replaced this one, which one), ("", -1) when none did."""
        mine = {c.key for c in texts[n][2]}
        for other, (_, text, acts, *_) in enumerate(texts):
            if other == n or not mine:
                continue
            if mine < {c.key for c in acts}:
                return min(earliest(c) for c in acts if c.key not in mine), other
            last = max(texts[n][2], key=lambda c: c.about)
            for m in (m for note in text.notes if _NOTE.match(note) for m in _TWIN.finditer(note)):
                if last.key == f"laws-{m['made']}-{m['number']}":
                    return us_dates(m["day"])[0] if m["day"] else f"{m['ended']}0101", other
        return "", -1

    @staticmethod
    def _version(words: str, page: Page) -> tuple[Text, list[Change], bool, list[tuple[str, str]]]:
        """(the text, its acts, whether the first of them brought it in, what of its history could not be read)."""
        lines = [line for line in map(flat, words.split("\n")) if line.strip("| ")]
        title, lines = (lines[0] if lines else ""), lines[1:]
        while lines and not re.search(r"[.\]?!:]$", title) and re.match(r"[a-z]", lines[0]):  # a title broken in two
            title = f"{title} {lines.pop(0)}"
        at = next((n for n, line in enumerate(lines) if _HISTORY.match(line)), len(lines))
        note = next((n for n, line in enumerate(lines) if _NOTE.match(line)), len(lines))
        body, notes = lines[: min(at, note)], tuple(lines[min(at, note) :])
        remarks = tuple(n for n in notes if not _HISTORY.match(n))
        if _GONE.match(title) and not body:
            history = " ".join([title.partition("(Prior")[0], *(n for n in remarks if re.match(r"NOTES?: *This section (?:was )?repealed by", n))])
            return Text("", (), (title, *notes), page, True), changes(history, remarks), False, unclear(history)
        history = " ".join(notes[: max(0, note - at)])
        return Text(title.rstrip("."), tuple(body), notes, page), changes(history, remarks), history.startswith("Added by"), unclear(history)

    def _on(self, day: str, mark: str, text: Text, acts: list[Change], begins: bool, odd: list[tuple[str, str]], others: frozenset[str] = frozenset()) -> Wording:
        about = f"{self.label}, {_law._iso_date(day)}"
        more: dict[str, Any] = {"title": text.title, "notes": text.notes, "changes": tuple(acts), "page": text.page}
        name = f"-{mark}" if mark else ""
        if not text.lines and not text.gone:
            return unknown(f"{about}: the file has the number and no words for it: {text.title!r}. Look at {self.link}", part=name, **more)
        if vague := next((said for year, said in odd if f"{year}0101" <= day < f"{int(year) + 4}0101"), ""):
            return unknown(f"{about}: the history names an act in a way that could not be read by program: {vague!r}. Look at {self.link}", part=name, **more)
        for m in (m for n in text.notes if _NOTE.match(n) for m in _TWIN.finditer(n)):
            until = us_dates(m["day"])[0] if m["day"] else f"{m['ended']}1231"
            if f"laws-{m['made']}-{m['number']}" not in others and f"{m['made']}0101" <= day < until:
                return unknown(f"{about}: another act had left a second text with this number, which was law until {_law._iso_date(until)}, and the file no longer has it: {flat(m[0])}. Look for it in the session laws", part=name, **more)
        today = day == _law._today8() and all(settled(c, day) for c in acts)
        told = tuple(f"a note of the source: {n[:400]!r}" for n in text.notes if _NOTE.match(n) and re.search(r"\bpurportedly\b|\beffective date\b", n, re.I))
        return replace(prove(self, day, replace(text, current=today), acts, begins=begins, told=told), part=name)

    def stale(self, day: str) -> str:
        return f"the site says that its statutes were last updated on {_law._iso_date(self.updated)}: a later act can be missing" if self.updated and day > self.updated else ""

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """The search of the site needs a browser, so this looks through the file of one title."""
        words = [w.strip('",.§') for w in query.split()]
        law = Section(state, "1", "1")
        titles = law._titles()
        act = next((w.upper() for w in words if w.upper() in titles), "") or max(titles, key=lambda t: fits(words, titles[t][0]))
        if act not in (w.upper() for w in words) and not fits(words, titles[act][0]):
            die(f"name the title of the statutes first, as in `fazan search --in us-ok 41 security deposit`. The titles: {'; '.join(f'{n} {name}' for n, (name, _) in titles.items())}", EXIT_USAGE if titles else EXIT_UPSTREAM, tool=TOOL)
        words = [w for w in words if w.upper() != act]
        law = Section(state, act, "1")
        rows: dict[str, tuple[int, dict[str, str]]] = {}
        for number, _, part in law._parts(titles[act][1])[0]:
            title = flat(part.strip("\n").partition("\n")[0])
            fit = 2 * fits(words, title) + (len(words) > 0 and " ".join(words).lower() in flat(part).lower())
            if fit and not _GONE.match(title) and not title.startswith("See the following") and re.fullmatch(state.section, number, re.I) and number not in rows:
                rows[number] = (-fit, {"id": f"{state.code}/{act}/{number}", "title": f"{act} O.S. § {number}: {title.rstrip('.')} ({titles[act][0]})", "citation_url": law.link})
        return [row for _, row in sorted(rows.values(), key=lambda r: r[0])]
