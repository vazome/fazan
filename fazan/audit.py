"""Check every citation of law and of judgments in a text against the official sources: `fazan audit`.

It finds the citations by program, reads each act once, and tells four things apart: what is wrong, what the writer says in own words
(the words of the law stand beside it, for the reader to compare), what could not be checked, and what is exact. It does not judge an
argument, and a citation that it does not recognise as one is not in its count."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
import re
import sys
from typing import Any, NamedTuple

from fazan import _law, cited, passages, quotes
from fazan._http import EXIT_NOT_FOUND, EXIT_USAGE, Call, die, run_cache, with_ctx
from fazan._law import _iso_date
from fazan.act import recognise
from fazan.stored import read_source

TOOL = "fazan"
Run = Callable[..., Call]
SHOWN = 900  # characters of a paragraph of the law beside what a writer says of it
TABLE = 900  # characters of a table that is shown whole
NEAR = 0.55  # of the words in the same order: below this a quotation is not a changed copy of a passage
MENTIONED = 6  # days that a text speaks of, for which an EU act is read too: each can be another consolidated text
SAID = 420  # characters of the writer's own sentences
AROUND = 480  # characters of the law around an exact quotation
SURELY_NEAR = 0.75  # share of the words, for a quotation that can be one of a contract
RULED = 1200  # characters of what a court decided
ELSEWHERE = 330  # characters of a sentence that limits the rule and stands at another place of the act


@dataclass
class Wording:
    """An article as it stood from one day on."""

    lines: list[str]
    at: str  # file and line
    begins: str = ""  # "" when the source does not tell it
    by: str = ""
    days: tuple[str, ...] = ()  # the days it was read for, when the source gives the law of a day and not its history
    gone: str = ""  # why it is no law, such as "REMOVED since 20130101, NOT IN FORCE"
    later: str = ""  # the last day from which a part of it has effect, when that is after the day it begins
    earlier: str = ""  # the first day from which a part of it had effect, when that is before the day it begins
    undated: bool = False  # the BOE gives no day from which it is the law: `begins` is the day it was published
    notes: tuple[str, ...] = ()  # of the BOE's editors, below the text

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    @property
    def court(self) -> list[str]:
        """The notes on judgments about it: the words that a court annulled stay in the text."""
        return [note for note in self.notes if passages.judgments(note)]

    def over(self, day: str) -> bool:
        """Whether the article was no law on a day. The mark stands on every wording of a provision that was removed, with the day of the removal."""
        return bool(self.gone) and (bool(self.days) or day >= (self._ends()[-1] if self._ends() else _law._today8()))

    def _ends(self) -> list[str]:
        """The day of the removal, or the two days between which it lies, or nothing where the source gives none."""
        return re.findall(r"\d{8}", self.gone)

    def doubt(self, day: str) -> str:
        """Why it is not certain that all these words were the law on a day on which the article was."""
        if self.gone and not self.days and not self.over(day) and (not self._ends() or day >= self._ends()[0]):
            return f"the article was removed {f'between {_iso_date(self._ends()[0])} and {_iso_date(self._ends()[-1])}' if self._ends() else 'on a day that the BOE does not give'}"
        if self.undated:
            return f"the BOE gives no day from which this wording is the law, only its publication on {_iso_date(self.begins)}"
        if self.later > day:
            return f"a part of this wording has effect only from {_iso_date(self.later)}"
        return f"a part of this wording had effect already from {_iso_date(self.earlier)}, and the BOE starts it on {_iso_date(self.begins)}" if self.begins > day and self.earlier else ""

    def since(self) -> str:
        return (f"published {_iso_date(self.begins)}, without a day from which it is the law" if self.undated else f"in force since {_iso_date(self.begins)}" if self.begins else f"as read for {', '.join(map(_iso_date, self.days))}" if self.days else "") + (f", written by {self.by}" if self.by else "")


@dataclass
class Law:
    id: str
    title: str = ""
    articles: dict[str, list[Wording]] = field(default_factory=dict)  # name of the article -> its wordings, the oldest first
    whole: bool = False  # every article is here, so that words can be looked for in all of them
    dated: bool = False  # each wording has the day it begins: the whole history is here
    notes: list[str] = field(default_factory=list)  # about the act as a whole
    faults: dict[str, str] = field(default_factory=dict)  # article -> why it was not found
    unread: str = ""  # why the act could not be read at all
    corrected: str = ""  # the whole text of an EU act with the corrigenda printed below it
    dates: dict[str, str] = field(default_factory=dict)  # of a Spanish act as a whole, as the BOE gives them, with its note on the end

    def _status(self, day: str, key: str = "") -> tuple[str, str]:
        """key: the article in question, as one can have ended with the act where another one did not."""
        if not self.dates:
            return "", ""
        from fazan import boe

        return boe._boe_act_status(self.dates, day, self.dates.get("note") or "", self.dates.get("repealed") or "", key.partition("\t")[0])

    def out_of_force(self, day: str, key: str = "") -> str:
        """Why the act as a whole was not the law on that day, or "". The BOE ends an act without closing its articles: their own dates do not tell."""
        status, why = self._status(day, key)
        return why if status in ("not_in_force", "not_yet_in_force") else ""

    def perhaps_over(self, day: str, key: str = "") -> str:
        """Why it is not certain that the act was the law on that day: some acts end in stages, or keep a few provisions."""
        status, why = self._status(day, key)
        return why if status == "unknown" else ""

    def in_force(self, day: str) -> bool:
        """Whether one of its articles was the law on that day. A final provision that outlived them is not enough."""
        articles = {key: wordings for key, wordings in self.articles.items() if re.match(r"a\d", key)} or self.articles
        return any(_on(wordings, day) and not self.out_of_force(day, key) for key, wordings in articles.items())


@dataclass
class Finding:
    """What is told about one citation. kind: wrong, read, unchecked, exact."""

    kind: str
    place: str
    what: str
    why: str
    more: list[str] = field(default_factory=list)


# ---------------- the text that is checked ----------------


def draft(path: str) -> str:
    """The words of a letter: a text or Markdown file, a .docx, a .pdf, or `-` for the standard input."""
    if path == "-":
        return sys.stdin.read()
    file = Path(path)
    if not file.is_file():
        die(f"{path}: no such file. Give the letter, brief or answer to check: .md, .txt, .docx or .pdf, or - for the standard input", EXIT_USAGE, tool=TOOL)
    body = file.read_bytes()
    if file.suffix.lower() == ".docx":
        from fazan import docx

        text = "\n\n".join([*(p.text for p in docx.paragraphs(body)), *docx.footnotes(body), *docx.endnotes(body)])
    elif file.suffix.lower() == ".pdf":
        from fazan._law import pdf_text

        text = pdf_text(body)
    else:
        text = body.decode("utf-8", "replace")
    if not text.strip():
        die(f"{path}: no words could be read in it. Save it as text and try again", EXIT_USAGE, tool=TOOL)
    return text


_LANGUAGES = {
    "SPA": "el la los las de del que se por con para una no su al lo como contrato", "ENG": "the of and to in that is for by with shall not was on as this be", "FRA": "le la les des du et que dans pour par une est qui sur aux ne pas",
    "DEU": "der die das und des den nicht mit ist von zu dem ein eine auf nach für", "ITA": "il la di che del della per non una con le dei sono alla gli", "POR": "o a os as do da que em não uma com para dos das ao por", "NLD": "de het een van en dat in te is op niet voor met zijn aan",
}


@lru_cache(maxsize=64)
def language(text: str) -> str:
    """The language of a text by its small words, in the three letters of the EU office."""
    words = re.findall(r"[^\W\d_]+", text.lower())
    return max(_LANGUAGES, key=lambda lang: sum(w in set(_LANGUAGES[lang].split()) for w in words))


def days_in(text: str, today: str) -> list[str]:
    """The days that a text speaks of, until today. Nobody has said which of them decides, so they only raise a question."""
    from fazan import _law

    found = {*_law.dates_in(text), *_law.us_dates(text), *_law.numeric_dates(text, day_first=language(text) != "ENG")}
    return sorted(d for d in found if "1900" < d < today)


# ---------------- words ----------------

_EDGE = " \t\"'.,;:!?()[]{}«»“”„‘’‚-–—*_"


def _words(text: str) -> list[str]:
    """The words for a comparison: without accents and the signs at their ends, which each print of a law sets in its own way, and with the signs inside a number."""
    return [w for raw in quotes.flat(text).split() if (w := _fold(raw.strip(_EDGE)))]


def _fold(word: str) -> str:
    return "".join("ñ" if letter in "ñÑ" else cited.plain(letter) for letter in word)


def iso(text: str) -> str:
    """The same text with its days as 2026-12-31."""
    return re.sub(r"\b(\d{4})(\d\d)(\d\d)\b", r"\1-\2-\3", text)


def _holds(text: str, quote: str) -> bool:
    """Whether the words of a quotation stand in this text, in order and without a gap; [...] stands for a gap."""
    have = " " + " ".join(_words(text)) + " "
    at = 0
    parts = [p for p in re.split(r"\[\s?(?:\.\.\.|…)\s?\]|\(\s?(?:\.\.\.|…)\s?\)|\.\.\.|…", quote) if _words(p)]
    for part in parts:
        words = " " + " ".join(_words(part)) + " "
        found = have.find(words, at)
        if found < 0:
            return False
        at = found + len(words) - 1
    return bool(parts)


def _nearest(quote: str, wordings: Iterable[tuple[str, Wording]]) -> tuple[float, str, Wording, list[str], str] | None:
    """(share of the words in order, article, its wording, what differs, the passage) of the passage most like a quotation."""
    wanted = [w for w in quotes.flat(quote).split() if w.strip(_EDGE)]
    keys = [_fold(w.strip(_EDGE)) for w in wanted]
    bag = set(keys)
    best = None
    for name, wording in wordings:
        for line in wording.lines:
            there = [w for w in quotes.flat(line).split() if w.strip(_EDGE)]
            plain = [_fold(w.strip(_EDGE)) for w in there]
            if len(bag & set(plain)) < NEAR * len(bag):
                continue
            blocks = [b for b in SequenceMatcher(None, keys, plain, autojunk=False).get_matching_blocks() if b.size]
            share = sum(b.size for b in blocks) / len(keys) if blocks else 0
            if best is None or share > best[0]:
                first, last = max(0, blocks[0].b - blocks[0].a), min(len(there), blocks[-1].b + blocks[-1].size + len(keys) - blocks[-1].a - blocks[-1].size)
                passage = there[first:last]
                changes = [
                    f"{' '.join(wanted[a:b]) or '(nothing)'!r} is {' '.join(passage[c:d]) or '(nothing)'!r} there"
                    for op, a, b, c, d in SequenceMatcher(None, keys, plain[first:last], autojunk=False).get_opcodes() if op != "equal"
                ]
                best = (share, name, wording, changes, " ".join(passage))
    return best if best and best[0] >= NEAR else None


_SPELLED = {
    word: n
    for n, words in {
        1: "un uno una one ein eine einen einem einer", 2: "dos two zwei", 3: "tres three drei", 4: "cuatro four vier", 5: "cinco five fünf", 6: "seis six sechs", 7: "siete seven sieben", 8: "ocho eight acht", 9: "nueve nine neun",
        10: "diez ten zehn", 11: "once eleven elf", 12: "doce twelve zwölf", 13: "trece thirteen dreizehn", 14: "catorce fourteen vierzehn", 15: "quince fifteen fünfzehn", 16: "dieciséis sixteen", 18: "dieciocho eighteen achtzehn", 20: "veinte twenty zwanzig",
        21: "veintiún veintiuno", 24: "veinticuatro", 25: "veinticinco", 30: "treinta thirty dreißig", 40: "cuarenta forty vierzig", 45: "cuarenta y cinco", 48: "cuarenta y ocho", 50: "cincuenta fifty fünfzig", 60: "sesenta sixty sechzig", 90: "noventa ninety neunzig", 100: "cien ciento hundert",
    }.items()
    for word in ([words] if " y " in words else words.split())
}
_UNIT = (
    r"(?P<day>d[ií]as?|days?|tagen?|tage)|(?P<month>mes(?:es)?|mensualidad(?:es)?|months?|monaten?|monate)|(?P<year>años?|anualidad(?:es)?|years?|jahren?|jahre)|(?P<hour>horas?|hours?|stunden?)|(?P<week>semanas?|weeks?|wochen?)"
    r"|(?P<share>%|por ciento|por 100|per cent|percent|prozent|vom hundert)|(?P<money>euros?|€|eur\b|pesetas)"
)
_DIGITS = r"(?:\d{1,3}(?:[. ]\d{3})+(?:,\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)(?!\d)"  # "artículo 10, 5 años": two numbers
_TERM = re.compile(rf"\b(?P<n>{'|'.join(sorted(map(re.escape, _SPELLED), key=len, reverse=True))}|{_DIGITS})\s?(?:\(\d+\)\s?)?(?:(?:primeros|primeras|first|ersten|calendar|working|business|full|whole)\s)?(?:{_UNIT})", re.I)
_MONEY = re.compile(rf"(?P<money>€|EUR)\s?(?P<n>{_DIGITS})")
_UNITS = {"day": "days", "month": "months", "year": "years", "hour": "hours", "week": "weeks", "share": "%", "money": "euros"}


def _terms(text: str) -> dict[tuple[float, str], str]:
    """Each number with its unit -> as it is written: {(5, "year"): "cinco años"}."""
    out: dict[tuple[float, str], str] = {}
    for m in [*_TERM.finditer(text), *_MONEY.finditer(text)]:
        said = m["n"].strip(" .,").lower()
        n: float | None = _SPELLED.get(said)
        if n is None:
            plain = said.replace(" ", "")
            plain = re.sub(r"[.,](?=\d{3}(?!\d))", "", plain)
            try:
                n = float(plain.replace(",", "."))
            except ValueError:
                continue
        unit = next(k for k, v in m.groupdict().items() if k != "n" and v)
        out.setdefault((n, unit), " ".join(m[0].split()).rstrip(" .,"))
    return out


# ---------------- reading the law ----------------


def _marks(p: passages.Passage) -> tuple[str, str, str, str]:
    """(written by, why it is no law, the last day from which a part has effect, the first from which one had it) from the heading of a passage."""
    by = next((m.removeprefix("norma ") for m in p.marks if m.startswith("norma ")), "")
    gone = next((m for m in p.marks if "NOT IN FORCE" in m and not m.startswith("ACT ")), "")
    later = max((m.rpartition(" ")[2] for m in p.marks if m.startswith("a part has effect only from ")), default="")
    earlier = min((m.rpartition(" ")[2] for m in p.marks if m.startswith("a part had effect already from ")), default="")
    return by, gone, later, earlier


def _spain(act: str, out: Path, run: Run) -> Law:
    """Every wording of every article of a Spanish act, in one request."""
    got = run(["boe", "text", act, "--all-versions"], out=out)
    law = Law(act, whole=True, dated=True)
    if got.code:
        law.unread = got.error
        return law
    path = Path(got.records[-1]["path"])
    body, record = read_source(path)
    law.title = path.read_text(encoding="utf-8").partition("\n")[0].removeprefix("# ")
    if record.get("act_status") not in ("in_force", None):
        law.notes.append(next((line for line in got.said if act in line and "WARNING" in line), f"the act is {record['act_status']}").partition("WARNING: ")[2] or f"the act is {record['act_status']}")
    law.dates = record.get("act_dates") or {}
    above = len(path.read_text(encoding="utf-8").splitlines()) - len(body.splitlines())
    lines = body.splitlines()
    for p in passages.read(body):
        if not p.heading:
            continue
        name = re.sub(r"^### (?:\S+ — )?", "", p.heading).partition(" [")[0]
        by, gone, later, earlier = _marks(p)
        begins = p.begins or next((m.rpartition("published ")[2] for m in p.marks if m.startswith("no effective date")), "")
        words = [line for line in lines[p.start + 1 : p.end] if line.strip() and not passages.is_note(line)]
        law.articles.setdefault(f"{p.provision}\t{name}", []).append(Wording(words, f"{path.name} line {above + p.start + 1}", begins, by, (), gone, later, earlier, not p.begins and bool(begins), tuple(dict.fromkeys(note.removeprefix(passages.BOE_NOTE) for note in p.notes))))
    return law


_OTHER_HEADING = re.compile(r"(?:Artikel|Articolo|Artigo)\s+(\d{1,3}[a-z]?)")


def _eu(act: str, lang: str, days: dict[str, str], out: Path, run: Run) -> Law:
    """An EU act as it stood on each day: one text for all its articles."""
    from fazan import eu_articles

    law = Law(act, whole=True)
    texts: dict[str, list[str]] = {}
    early = ""
    for day in sorted(set(days.values())):
        got = run(["eu", "text", act, "--as-of", day, "--lang", lang], out=out)
        if got.code:
            if "did not exist yet" in got.error:  # which is an answer
                early = got.error
            else:
                law.faults[day] = got.error
            continue
        texts.setdefault(str(got.records[-1]["path"]), []).append(day)
    if not texts:
        law.unread = next(iter(law.faults.values()), early or "nothing was read")
        return law
    for path, read_for in texts.items():
        body, record = read_source(Path(path))
        above = len(Path(path).read_text(encoding="utf-8").splitlines()) - len(body.splitlines())
        lines = body.splitlines()
        law.corrected = body if "### CORRIGENDUM" in body else law.corrected
        if lang in eu_articles.LANGS:
            spans = eu_articles.article_lines(body)
        else:
            starts: list[tuple[int, str]] = []
            for n, line in enumerate(lines):
                if (found := _OTHER_HEADING.fullmatch(line.strip())) and int(re.match(r"\d+", found[1])[0]) in ((last := int(re.match(r"\d+", starts[-1][1])[0]) if starts else 0), last + 1):
                    starts.append((n, found[1]))
            spans = {name: (at, end) for (at, name), end in zip(starts, [*(n for n, _ in starts[1:]), len(lines)])}
        for name, (a, b) in spans.items():
            law.articles.setdefault(f"{name}\tArticle {name}", []).append(Wording(eu_articles.tidy("\n".join(lines[a + 1 : b])).splitlines(), f"{Path(path).name} line {above + a + 1}", days=tuple(read_for)))
        annexes = [n for n, line in enumerate(lines) if re.match(r"(?:ANNEXE?|ANEXO|ANHANG|ALLEGATO)\b", line.strip())]
        for a, b in zip(annexes, [*annexes[1:], len(lines)]):
            name = " ".join(lines[a].split()[:2])
            law.articles.setdefault(f"{name}\t{name}", []).append(Wording(eu_articles.tidy("\n".join(lines[a:b])).splitlines(), f"{Path(path).name} line {above + a + 1}", days=tuple(read_for)))
        law.title = law.title or next((line for line in lines if re.match(r"(?:COMMISSION |COUNCIL )?(?:REGULATION|DIRECTIVE|DECISION|REGLAMENTO|DIRECTIVA|DECISIÓN|VERORDNUNG|RICHTLINIE|RÈGLEMENT)", line)), "")[:160]
    return law


def _elsewhere(act: str, articles: list[str], days: dict[str, str], out: Path, run: Run) -> Law:
    """The articles of any other country's act on each day, in the way `compare` reads them."""
    from fazan import article as article_names

    law, kind = Law(act), recognise(act).source
    events = [part for name, day in days.items() if name != "today" for part in ("--event", f"{name}={_iso_date(day)}")] or ["--event", f"asked={_iso_date(days['today'])}"]
    for name in articles:
        got = run([kind, "applicable", act, "--article", name, *events], out=out)
        if got.code:
            near = article_names.nearest(kind, act, name, got, run)
            law.faults[name] = " ".join([got.error.partition("ERROR: ")[2] or got.error, *near])[:400]
            if got.code != EXIT_NOT_FOUND:
                law.unread = law.faults[name]
            continue
        path = Path(got.records[-1]["path"])
        body, _ = read_source(path)
        above, lines = len(path.read_text(encoding="utf-8").splitlines()) - len(body.splitlines()), body.splitlines()
        law.title = law.title or path.read_text(encoding="utf-8").partition("\n")[0].removeprefix("# Which law applied: ").rpartition(",")[0]
        last: tuple[str, ...] = ()
        for p in passages.read(body):
            if p.heading and not p.rule:
                last = p.days or last
                by, gone, later, earlier = _marks(p)
                words = [line for line in lines[p.start + 1 : p.end] if line.strip() and not passages.is_note(line)]
                only_then = any(m.startswith("text of the act on ") for m in p.marks)  # the source does not say since when
                if words and words != ["[not known]"]:
                    law.articles.setdefault(f"{name}\t{name}", []).append(Wording(words, f"{path.name} line {above + p.start + 1}", "" if only_then else p.begins, by, last, gone, later))
    return law


def _article_of(law: Law, asked: str, item: _Item | None = None) -> tuple[str, str]:
    """(key of the article in law.articles, or "" and why not). A decree and the regulation that it approves each have an article 4: then the one
    that holds the quotation of the item, or that shares most words with what it says."""
    from fazan import boe

    if item and item.key:
        return item.key, ""
    if law.id.startswith("BOE-") or law.dated:
        blocks = [{"id": key.partition("\t")[0], "titulo": key.partition("\t")[2]} for key in law.articles]
        from fazan._http import call_command

        found: list[dict[str, Any]] = []
        call = call_command([], lambda: found.extend(boe._resolve_boe_articles(blocks, asked, law.id, every=True)))
        keys = [f"{b['id']}\t{b['titulo']}" for b in found]
        if item and len(keys) > 1:
            said = {cited.plain(w)[:6] for w in re.findall(r"[^\W\d_]{4,}", " ".join([item.claim, *item.quotes, *item.after]))}
            share = lambda w: sum(word in {cited.plain(x)[:6] for x in re.findall(r"[^\W\d_]{4,}", w.text)} for word in said)  # noqa: E731
            keys.sort(key=lambda key: max(((sum(_holds(w.text, q) for q in item.quotes), share(w)) for w in law.articles[key]), default=(0, 0)), reverse=True)
        return (keys[0], "") if keys else ("", call.error.partition("ERROR: ")[2])
    low = " ".join(asked.lower().split())
    for key in law.articles:
        if low in (key.partition("\t")[0].lower(), key.partition("\t")[2].lower()):
            return key, ""
    if law.faults.get(asked):
        return "", law.faults[asked]
    numbers = [key.partition("\t")[0] for key in law.articles if key[:1].isdigit()]
    return "", f"{law.id} has no article {asked}" + (f": its last one is {numbers[-1]}" if numbers else "")


def _on(wordings: list[Wording], day: str) -> list[Wording]:
    """The wording of a day: the last published that has begun. More than one when a part of the newest has effect later, or a part of a later one had it already."""
    read_for = [w for w in wordings if day in w.days]
    if read_for or any(w.days for w in wordings):
        return read_for
    begun = [w for w in wordings if not w.begins or w.begins <= day]
    dated = max((n for n, w in enumerate(begun) if not w.undated), default=len(begun) - 1)
    waits = min([n for n, w in enumerate(begun) if w.later > day and not w.undated] + [dated + 1])  # from here on it is open which of them counts
    return [*(begun[max(waits - 1, 0) : dated + 1]), *begun[dated + 1 :][-1:], *(w for w in wordings if w.begins > day and "" < w.earlier <= day)]


def _since(wordings: list[Wording], w: Wording, words: str) -> str:
    """Since when these words are the law: an article can be written anew later without a change in them. Or on which days, where the source
    tells no more: a reader who sees only the first of them reads the law again for the day that counts."""
    if w.days:
        read = {day for other in wordings for day in other.days}
        same = {*w.days, *(day for other in wordings if not other.gone and _holds(other.text, words) for day in other.days)}
        return ("the same words on every day above" if same == read and len(read) > 1 else f"as read for {', '.join(map(_iso_date, sorted(same)))}") + (f", written by {w.by}" if w.by else "")
    first = w
    for older in reversed(wordings[: next((n for n, other in enumerate(wordings) if other is w), 0)]):
        if older.over(w.begins) or not _holds(older.text, words):
            break
        first = older
    return first.since() + (f"; the article as it stands since {_iso_date(w.begins)}" if first is not w else "")


_GONE = re.compile(r"^\W*(?:derogad[oa]|suprimid[oa]|sin contenido|anulad[oa]|repealed|deleted|omitted|weggefallen|aufgehoben|abrogé)\W*$", re.I)
_COUNTED = ("", *("uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince".split()))


_NUMBER = re.compile(r"\W?(?P<open>\(?)(?:Abs\. )?(?P<n>\d{1,2}|[A-Z][a-zé]+)(?P<sign>\.?[ºª°]|[.)])(?:\s|$|-)")


class _Paragraphs(dict[str, list[str]]):
    """"1", "2" ... -> the lines of the paragraph. doubt: a list inside one is counted as the paragraphs are, and nothing tells where it ends."""

    doubt = False


def _paragraphs(lines: list[str]) -> _Paragraphs:
    """The numbered paragraphs of an article. Only numbers that count up from one, written as the first one is: "1.º" under "a)" of paragraph 2,
    and "1." under "(2)", are items of that paragraph."""
    read: list[int] = []  # the number of each line, or 0
    style = ""
    for line in lines:
        m = _NUMBER.match(line)
        n = (int(m["n"]) if m["n"].isdigit() else _COUNTED.index(m["n"].lower()) if m["n"].lower() in _COUNTED[1:] else 0) if m else 0
        written = f"{m['open']}{'1' if m['n'].isdigit() else 'one'}{re.sub('[ºª°]', 'º', m['sign'])[-1]}" if m and n else ""
        style = style or written
        read.append(n if written and written == style else 0)
    out = _Paragraphs()
    inner = began = 0  # the last number of a list inside a paragraph that is counted in the same way, and the line where it begins
    for at, (line, n) in enumerate(zip(lines, read)):
        outer = int(next(reversed(out))) if out else 0
        if n == 1 and out:
            inner, began, n = 1, at, 0
        elif inner and n == inner + 1:
            rest = read[at + 1 :]
            rest = rest[: rest.index(1)] if 1 in rest else rest
            goes_on = n != outer + 1 or n in rest  # the paragraph of this number comes later
            if not goes_on:  # "…; 2. …; 3. …." ends with its full stop. Where every item has one, nothing tells
                items = all(read[k] == 0 or lines[k - 1].rstrip().endswith((";", ",", " y", " o", " und", " oder", " and", " or")) for k in range(began + 1, at))
                before = lines[at - 1].rstrip()
                goes_on = not (items and inner > 1 and before.endswith((".", "»", "”")))
                out.doubt = out.doubt or goes_on and not before.endswith((";", ",", ":"))
            if goes_on:
                inner, n = n, 0
        if n > outer and (n == outer + 1 or n > len(out) and out):
            out[str(n)], inner = [line], 0
        elif out:
            out[next(reversed(out))].append(line)
    return out


def _told(law: Law, c: cited.Cited) -> str:
    return f"{'art. ' if re.match(r'\d|[LRD]\*?\.?\s?\d', c.article) and not law.id.startswith('de/') else '§ ' if c.article[:1].isdigit() else ''}{c.article}{f'({c.paragraph})' if c.paragraph else ''} {law.id}".strip()


_ONE_LETTER = r"\(?[a-zñ]{1,2}(?:\s(?:bis|ter|qu[aá]ter))?\)"
_LETTERS = rf"(?P<letters>{_ONE_LETTER}(?:(?:\s?,\s?|\s(?:y|e|o|u|and|or|und|oder)\s){_ONE_LETTER})*)(?!\s(?:a|to|bis)\s{_ONE_LETTER})"
_LETTER_BEHIND = re.compile(rf"(?:\d[ºª]?|\bletras?|\bBuchst\.?|\)|\bbis|\bter)[.,]?\s?{_LETTERS}|\d\.(?P<bare>[a-zñ])(?![\w)])")
_LETTER_BEFORE = re.compile(rf"\b(?:letras?|apartados?|incisos?|supuestos?|causas?|points?|Buchst\.?)\s{_LETTERS}\s(?:del?|en el|of|des)\s(?:\w+\s)?$")
_LISTED_ITEM = re.compile(r"\W?\(?(?:[a-zñ]{1,2}(?:\s(?:bis|ter|qu[aá]ter))?|\d{1,2}|[ivx]{1,4})\)|\W?\d{1,2}\.[ºª]|\|")


def _letters(c: cited.Cited, claim: str = "") -> list[str]:
    """The letters that are cited: "d" of "artículo 52.d)", "52.d" and "la letra d) del artículo 52", "b bis" of "37.3.b bis)", "f" of "Article 6(1)(f)"."""
    words, claim = " ".join(c.words.split()), " ".join(claim.split())
    found = [*_LETTER_BEHIND.finditer(words)][-1:] or ([m] if words in claim and (m := _LETTER_BEFORE.search(claim[: claim.index(words)])) else [])
    return [one for m in found for one in ([m["bare"]] if m.groupdict().get("bare") else re.findall(r"([a-zñ]{1,2}(?:\s(?:bis|ter|qu[aá]ter))?)\)", m["letters"]))]


def _of_letter(lines: list[str], letter: str) -> list[str]:
    """The lines that begin with that letter."""
    return [line for line in lines if re.match(rf"\W?\(?{re.escape(letter)}\)", line)]


def _empty(line: str) -> bool:
    """Whether a line of a list has its letter and no rule: "d) (Derogada)"."""
    return bool(_GONE.match(re.sub(r"^\W?\(?[a-zñ ]{1,8}\)", "", line)))


def _beside(claim: str, lines: list[str], size: int = SHOWN, letters: Iterable[str] = ()) -> str:
    """The sentences of an article that what a writer says is about: the whole of it when it is short. The letter that is cited is always there,
    and so is the sentence that opens a list, when a part of the list is shown: it says for whom, and from when a term runs."""
    whole = " ".join(" ".join(lines).split())
    if len(whole) <= size:
        return whole
    stems = lambda text: {cited.plain(w)[:6] for w in re.findall(r"[^\W\d_]{4,}", text)}  # noqa: E731
    parts = [(at, s) for at, line in enumerate(lines) for s in re.split(r"(?<=[.;:])\s+(?=[A-ZÁÉÍÓÚÄÖÜ¿«(])", line) if s.strip()]
    asked, held = stems(claim), [stems(p) for _, p in parts]
    weight = {w: 1 / sum(w in h for h in held) for w in asked if any(w in h for h in held)}
    claimed = _terms(claim)
    units = {u for _, u in claimed}
    score = [sum(weight[w] for w in asked & h) + (0.7 if units & {u for _, u in _terms(p)} else 0) + (2 if p.startswith("|") and claimed.keys() & _terms(p).keys() else 0) for (_, p), h in zip(parts, held)]
    cited_lines = [line for letter in letters for line in _of_letter(lines, letter)[:2]][:4]
    must = {at for at, line in enumerate(lines) if line in cited_lines}
    chosen = _table(claim, [p for _, p in parts])
    left = size - sum(len(parts[n][1]) + 1 for n in chosen) // 2  # a table is short lines: the sentence above it has to be read too
    for n in sorted(range(len(parts)), key=lambda n: (parts[n][0] not in must, -score[n])):
        if n not in chosen and len(parts[n][1]) + 4 <= left and (score[n] > 0 or not chosen or parts[n][0] in must):
            chosen.add(n)
            left -= len(parts[n][1]) + 4
        elif not chosen:
            return parts[n][1][:size] + "..."
    opening = {at: next((k for k in range(at - 1, -1, -1) if not _LISTED_ITEM.match(lines[k])), -1) for at in {parts[n][0] for n in chosen} if _LISTED_ITEM.match(lines[at])}
    chosen |= {next(n for n in reversed(range(len(parts))) if parts[n][0] == at) for at in opening.values() if at >= 0 and lines[at].rstrip().endswith(":")}
    out, last = [], -1
    for n in sorted(chosen):
        out += (["[...]"] if n != last + 1 else []) + [parts[n][1]]
        last = n
    return " ".join([*out, *(["[...]"] if last != len(parts) - 1 else [])])


def _table(claim: str, parts: list[str]) -> set[int]:
    """The rows of a small table, when the claim gives a figure: which row it is about often stands in another sentence of the letter."""
    for c in cited.laws(claim):
        claim = claim.replace(c.words, " ")
    rows = {n for n, p in enumerate(parts) if p.startswith("|")}
    return rows if re.search(r"\d", claim) and 1 < len(rows) and sum(len(parts[n]) for n in rows) <= TABLE else set()


# ---------------- one citation ----------------


@dataclass
class _Item:
    cite: cited.Cited
    place: str
    quotes: list[str]
    claim: str  # the writer's sentence without its quotations
    after: list[str] = field(default_factory=list)  # the sentences that follow it, up to the next citation or the end of the paragraph
    other: bool = False  # the sentence speaks of a contract, a letter or such, whose words these can be
    key: str = ""  # of the article in Law.articles, where the text names the act alone and the words told which article it is


def _place(text: str, at: int) -> str:
    """Where a citation stands: the number of its paragraph, when the letter counts them, and its line."""
    above = text[:at]
    line = above.count("\n") + 1
    block = text[above.rfind("\n\n") + 1 :].lstrip()
    start = re.match(r"(?:#+\s*)?(\d{1,3}(?:\.\d{1,2})?)[.)]\s", text[above.rfind("\n") + 1 :].lstrip("*> ")) or re.match(r"(?:#+\s*|\*+)?(\d{1,3})[.)]\s", block)
    return f"point {start[1]}, line {line}" if start else f"line {line}"


# "Dice así: «...»" goes on about the article named before. "El contrato dice: «...»" and "Me escribió: «...»" do not.
_SAYS_THE_LAW = re.compile(r"\b(?:dice|dispone|establece|señala|prevé|reza|precepto|art[ií]culo|apartado|norma|redacci[oó]n|literal\w*|tenor|reads?|provides?|states?|says|provision|section|lautet|bestimmt|heißt es|Vorschrift|Wortlaut|dispose|prévoit|énonce)\b", re.I)
_ANOTHER_TEXT = re.compile(r"\b(?:contrat\w*|cl[aá]usula|carta|correo|e-?mail|mensaje|escrito|escribi\w*|respuesta|factura|contract|clause|letter|message|wrote|notice|Vertrag\w*|Klausel|Schreiben|Brief|Nachricht|schrieb|lettre|courriel|écrit)\b", re.I)


_LISTED = re.compile(r"\s*(?:\(?(?:\d{1,2}|[a-z]{1,3})[.)ºª]|[-*•–])\s")
# "(en adelante, «la Ley de Arrendamientos»)" gives a name, and quotes nothing.
_NAMES_IT = re.compile(r"(?:en (?:adelante|lo sucesivo)|hereinafter|hereafter|im folgenden|nachfolgend|ci-après)\b[^\n.;]{0,25}$", re.I)


def _intro(text: str, low: int) -> tuple[int, int] | None:
    """Where the paragraph stands that leads a list: it ends with a colon, and only points of the list are between."""
    while low > 0:
        start = text.rfind("\n\n", 0, low)
        one = text[start + 2 if start >= 0 else 0 : low]
        if one.rstrip().endswith(":"):
            return max(start, 0), low
        if not _LISTED.match(one):
            return None
        low = start
    return None


def _items(text: str, known: dict[str, str], courts: Iterable[cited.Judgment] = ()) -> tuple[list[_Item], list[cited.Act], dict[int, list[str]]]:
    """Each provision cited, with the quotations and the sentence that belong to it, and each quotation under an act whose article is not named; the acts
    named with neither; and the quotations that stand behind a judgment: where it begins -> the words."""
    found = cited.laws(text, known)
    alone = [c.act for c in found if not c.article and c.act]
    cites = [c for c in found if c.article]
    spans = [(a, a + len(text[a:b].rstrip("\n")), words) for a, b, words, short in quotes._read_quotes(text) if (not short or len(words.split()) > 3) and not _NAMES_IT.search(text[max(0, a - 60) : a])]
    marked = text
    for a, b, _ in spans:
        marked = marked[:a] + re.sub(r"[^\n]", "\0", marked[a:b]) + marked[b:]
    outside = [c for c in cites if "\0" not in marked[c.start : c.start + 4]]  # an article named inside a quotation is the law's own reference
    named = cited.acts(marked, known)
    loose: list[_Item] = []
    held: dict[int, list[str]] = {}
    ruled: dict[int, list[str]] = {}
    german = language(text) == "DEU"
    full_stop = re.compile(r"(?<!\d)[.;!?]\s+|[;!?]\s+" if german else r"[.;!?]\s+")  # "am 10. Mai" goes on
    free = [x for x in named if not any(c.act and c.act.start == x.start for c in outside)]
    for a, b, words in spans:
        low, high = text.rfind("\n\n", 0, a), text.find("\n\n", b)
        begins = max([m.end() for m in full_stop.finditer(marked[:a])] + [low + 2 if low >= 0 else 0])
        ends = b + m.end() if (m := re.search(r"[.;!?](?=\s|$)|\n\n", marked[b:])) else len(text)
        here = lambda x: begins <= x.start < ends  # noqa: E731  # in the sentence of the quotation
        beside = lambda x: (not here(x), a - x.end if x.end <= a else x.start - b + 15 if x.start >= b else 0)  # noqa: E731
        within = lambda x: low <= x.start and (high < 0 or x.start < high)  # noqa: E731
        near = [n for n, c in enumerate(outside) if within(c)]
        above = low
        while above > 0 and not re.search(r"[^\W\d_]{2}", marked[above:a]):  # set off in a paragraph of its own, it belongs to the one above
            above = text.rfind("\n\n", 0, above)
        if above < low and not near:
            near = [n for n, c in enumerate(outside) if above <= c.start < a][-1:]
        court = max((j for j in courts if above <= j.start and j.end <= a), key=lambda j: j.start, default=None)
        acts = [x for x in free if within(x) or above <= x.start < a]
        if not near and (behind := next((j for j in courts if b <= j.start and re.fullmatch(r"[\s(,;–—-]*", marked[b : j.start])), None)):  # "«...» (STC 999/2019)"
            court, acts = behind, []
        if near and (closer := [x for x in acts if here(x)]) and not any(here(outside[n]) for n in near):  # a law in this sentence, and the article in another one
            near, acts = [], closer
        intro = marked[max(above, 0) : a]
        if not near and not court and not acts:
            listed = _intro(marked, low) if _LISTED.match(marked[low + 2 if low >= 0 else 0 : a]) else None
            if listed:  # "b) Registro: «...»" under "Dos reglas de la Ley 29/1994:"
                near = [n for n, c in enumerate(outside) if listed[0] <= c.start < listed[1]][-1:]
                acts = [x for x in free if listed[0] <= x.start < listed[1]]
            elif _SAYS_THE_LAW.search(intro) and not _ANOTHER_TEXT.search(intro):  # "Dice así:"
                near = [n for n, c in enumerate(outside) if c.start < a][-1:]
                court = max((j for j in courts if j.end <= a), key=lambda j: j.start, default=None)
                acts = [x for x in free if x.end <= a and all(x.start > outside[n].start for n in near) and not (court and court.start > x.start)][-1:]
                near, court = ([], None) if acts else (near, court)
        if court and not any(court.start < outside[n].start < a for n in near) and not any(court.start < x.start < a for x in acts):
            ruled.setdefault(court.start, []).append(words)
            continue
        if near:
            best = min(near, key=lambda n: beside(outside[n])[1])
            held.setdefault(best, []).append(words)
        elif acts:
            act = min(acts, key=beside)
            loose.append(_Item(cited.Cited(a, b, act.words, act), _place(text, a), [words], " ".join(re.sub(r"\0+", " ... ", marked[begins:ends]).split()), other=bool(_ANOTHER_TEXT.search(marked[begins:a]))))
    items = []
    ordinal = re.compile(r"\b\d{1,2}\.\s*$" if german else r"(?!)")  # "des 25. Lebensjahres" is no end of a sentence
    goes_on = re.compile(rf"\b(?:arts?|n[úu]m|Abs|Nr|No|Art|ss?|Sr|Sra|D|Dr|Mr|Mrs|S|pp?|apdo)\.\s*$|{ordinal.pattern}", re.I)
    # "für Nr. 1 und 2. Der Mieter zahlte": here the full stop ends the sentence. "am 1. und 2. Mai" goes on.
    ends_there = re.compile(r"(?:\b(?:und|oder|bis)|,)\s\d{1,2}\.\s+(?:Der|Die|Das|Den|Dem|Ein|Eine|Es|Er|Sie|Wir|Ich|Im|In|Am|An|Auf|Auch|Nach|Dies\w*|Für|Bei|Mit|Wenn|Hier\w*|Da\w*|So|Zu\w*|Ab|Als|Aber|Doch|Wer|Wird|Ist|Kein\w*)\b") if german else re.compile(r"(?!)")
    stops = {m.start() + m[0].index(".") + 1 for m in ends_there.finditer(marked)}
    for n, c in enumerate(outside):
        before = max(marked.rfind("\n", 0, c.start), *(m.end() for m in re.finditer(r"[.;!?]\s+(?=[A-ZÁÉÍÓÚÄÖÜ¿«\"“\0])", marked[: c.start]) if m.start() + 1 in stops or not goes_on.search(marked[: m.end()])), -1, 0)
        ends = next((c.end + m.end() for m in re.finditer(r"[.;!?](?=\s+[A-ZÁÉÍÓÚÄÖÜ¿«\"“\0]|\s*\n|\s*$)", marked[c.end :]) if c.end + m.end() in stops or not ordinal.search(marked[: c.end + m.end()])), len(marked))
        claim = " ".join(re.sub(r"\0+", " ... ", marked[max(0, before) : ends]).replace("\0", "").split())
        stop = min([end for end in (marked.find("\n\n", ends),) if end >= 0] + [o.start for o in outside if o.start >= ends] + [len(marked)])
        rest = re.sub(r"\0+", " ... ", marked[ends:stop]).replace("\0", "")
        after = [" ".join(s.split()) for s in re.split(rf"(?<=[.;!?]){r'(?<!\b\d\.)(?<!\b\d\d\.)' if german else ''}\s+(?=[A-ZÁÉÍÓÚÄÖÜ¿«\"“])", rest) if s.strip()]
        items.append(_Item(c, _place(text, c.start), held.get(n, []), claim, after if stop == len(marked) or marked[stop] == "\n" else after[:-1]))  # the last one belongs to the next citation
    told = {i.cite.act.start for i in loose if i.cite.act}
    return [*items, *loose], [act for act in alone if act.start not in told], ruled


def _older(item: _Item, law: Law, found: Finding, today: str, mentioned: list[str]) -> Finding:
    """Without dates of the case: whether the words found are newer than a day that the text speaks of."""
    key = _article_of(law, item.cite.article, item)[0]
    now = _on(law.articles.get(key, []), today)
    if found.kind not in ("exact", "read") or not now:
        return found
    said = lambda w: _beside(item.claim, _paragraphs(w.lines).get(item.cite.paragraph, w.lines))  # noqa: E731
    days: dict[int, list[str]] = {}
    for day in mentioned:
        if (then := _on(law.articles[key], day)) and then[-1] is not now[-1] and not then[-1].over(day):
            other = not all(_holds(then[-1].text, q) for q in item.quotes) if item.quotes else _terms(said(then[-1])) != _terms(said(now[-1]))
            if other:
                days.setdefault(id(then[-1]), []).append(day)
    if not days:
        return found
    at, listed = list(days.items())[-1]
    old = next(w for w in law.articles[key] if id(w) == at)
    near = _nearest(item.quotes[0], [(key, old)]) if item.quotes else None
    return replace(found, kind="read", why=f"LOOK FIRST: THESE WORDS ARE NEWER THAN A DAY IN THE TEXT, which speaks of {', '.join(map(_iso_date, listed[-4:]))}. They are the law {_since(law.articles[key], now[-1], item.quotes[0] if item.quotes else said(now[-1]))}",
                   more=[*(found.more or [f"Claim: {item.claim[:SAID]}"]), f"On {_iso_date(listed[-1])} ({_since(law.articles[key], old, near[4] if near else said(old))}): {near[4][:600] if near else said(old)}"])


def _check(item: _Item, law: Law, days: dict[str, str], _all_days: dict[str, str] | None = None) -> Finding:
    c, _all_days = item.cite, _all_days or days
    guess = f" (the text does not say of which act: taken for {law.id}, named before)" if c.guessed else ""
    what = f"{c.words[:110]} [{_told(law, c)}]{guess}"
    say = lambda kind, why, *more: Finding(kind, item.place, what, why, [m for m in more if m])  # noqa: E731
    if law.unread and not law.articles:
        return say("unchecked", f"{law.id} could not be read: {law.unread.partition('ERROR: ')[2] or law.unread}"[:400])
    if failed := {name: day for name, day in days.items() if day in law.faults}:  # the source did not answer for that day, which says nothing on the law
        why = f"NOT READ for {', '.join(f'{name} {_iso_date(day)}' for name, day in failed.items())}: {(law.faults[next(iter(failed.values()))].partition('ERROR: ')[2] or law.faults[next(iter(failed.values()))])[:200]}"
        if len(failed) == len(days):
            return say("unchecked", why)
        found = _check(item, law, {name: day for name, day in days.items() if name not in failed}, _all_days)
        # The article, the paragraph or the words can be those of the day that was not read.
        return replace(found, kind="unchecked" if found.kind == "wrong" else "read" if found.kind == "exact" else found.kind, why=f"LOOK FIRST: {why}. For the other days: {found.why}")
    key, missing = _article_of(law, c.article, item)
    if not key:
        if law.unread:
            return say("unchecked", missing[:400])
        where = [name for name in law.articles if any(_holds(w.text, q) for q in item.quotes for w in law.articles[name])]
        return say("wrong", f"NO SUCH ARTICLE: {missing}"[:400], f"The quoted words stand in {', '.join(w.partition('\t')[2] for w in where[:3])}" if where else "")
    wordings = law.articles[key]
    named = {name: _on(wordings, day) for name, day in days.items()}
    there = {name: w for name, w in named.items() if w}
    if there and not law.dated and not law.whole and len(there) < len(named):  # a source with the law of today only
        days = {name: day for name, day in days.items() if name in there}
        unknown = ", ".join(f"{name} {_iso_date(day)}" for name, day in _all_days.items() if name not in there)
        found = _check(item, law, days, _all_days)
        return replace(found, kind="read" if found.kind == "exact" else found.kind, why=f"{found.why}. NOT KNOWN here what it said on {unknown}: look whether it changed")
    if not there:
        first = next((w.begins for w in wordings if w.begins), "")
        return say("wrong", f"NOT IN FORCE on {', '.join(f'{n} {_iso_date(d)}' for n, d in days.items())}" + (f": its first wording starts on {_iso_date(first)}" if first else ""))
    over = {name: w[-1] for name, w in there.items() if w[-1].over(days[name]) or _GONE.match(" ".join(w[-1].lines[1:] or w[-1].lines))}
    called = lambda names: ", ".join(name if name == _iso_date(days[name]) else f"{name} {_iso_date(days[name])}" for name in names)  # noqa: E731
    shown_days = lambda names: f"all {len(days)} days" if len(names := list(names)) == len(days) > 2 else called(names)  # noqa: E731
    if len(over) == len(there):
        w = next(iter(over.values()))
        return say("wrong", f"REPEALED on {shown_days(over)}: {w.gone or w.since()}" + (f", and not yet on {shown_days(n for n in days if n not in over)}" if len(over) < len(days) else ""), _last_words(wordings, item))
    live = {name: w for name, w in there.items() if name not in over}
    item = _goes_on(item, [w for ws in live.values() for w in ws])
    notes = [f"REPEALED on {shown_days(over)}, but the law on {shown_days(live)}"] if over else []
    if c.paragraph:
        counts = {name: _paragraphs(w[-1].lines) for name, w in live.items()}
        if all(n and c.paragraph not in n and not n.doubt for n in counts.values()):
            last = list(next(iter(counts.values())))
            return say("wrong", f"NO PARAGRAPH {c.paragraph} in this article: it has {last[0]} to {last[-1]}" + (f" on {shown_days(live)}" if len(days) > 1 else ""), _best(item, next(iter(live.values()))[-1].lines))
        if (named := re.search(r"\b(?:Satz|S\.)\s?(\d)\b", c.words)) and all(0 < _sentences(n[c.paragraph]) < int(named[1]) for n in counts.values() if c.paragraph in n):
            there = next(n[c.paragraph] for n in counts.values() if c.paragraph in n)
            return say("wrong", f"NO SENTENCE {named[1]} in this paragraph: it has {_sentences(there)}" + (f" on {shown_days(live)}" if len(days) > 1 else ""), f"The law: \"{_beside(item.claim, there, 2 * SHOWN)}\"")
    for letter in _letters(c, item.claim):
        rows = {name: _of_letter(_paragraphs(w[-1].lines).get(c.paragraph, w[-1].lines), letter) for name, w in live.items()}
        if ended := [name for name, lines in rows.items() if lines and all(map(_empty, lines))]:
            before = next((line for w in reversed(wordings) for line in _of_letter(_paragraphs(w.lines).get(c.paragraph, w.lines), letter) if not _empty(line)), "")
            line = rows[ended[0]][0]
            return say("wrong", f"LETTER {letter}) IS REPEALED on {shown_days(ended)}" + (f", and not on {shown_days(n for n in live if n not in ended)}" if len(ended) < len(live) else "") + f": the article says \"{line}\" ({_since(wordings, live[ended[0]][-1], line)})",
                       f"Claim: {item.claim[:SAID]}", f"Before that it said: \"{before[:SHOWN]}\"" if before else "", *notes)
    if item.quotes:
        told = [_quoted(q, item.claim, c, law, key, live, days, shown_days) for q in item.quotes]
        worst = next((t for kind in ("wrong", "read", "exact") for t in told if t[0] == kind))
        if worst[0] != "exact":
            return say(worst[0], worst[1], *worst[2], *notes)
        every = list({id(w): w for ws in live.values() for w in ws}.values())
        cut = next((more for q in item.quotes if (more := _cut_off(q, every, item))), "")
        if not _own_words(item):
            around = _around(item, next(iter(live.values()))[-1])
            return say("read", f"LOOK FIRST: {cut}. What is quoted is {worst[1]}", f"Claim: {item.claim[:SAID]}", *notes, around) if cut else say("exact", worst[1], *notes, around)
    found = _in_own_words(item, live, wordings, say, shown_days, notes, bool(item.quotes))
    if item.quotes and cut:
        found = replace(found, why=f"{found.why}; and {cut}" if found.why.startswith("LOOK FIRST") else f"LOOK FIRST: {cut}. What is quoted is exact")
    if absent := {name: day for name, day in days.items() if name not in there}:
        first = next((w.begins for w in wordings if w.begins), "")
        before = f"NOT IN FORCE on {', '.join(name if name == _iso_date(day) else f'{name} {_iso_date(day)}' for name, day in absent.items())}" + (f": its first wording starts on {_iso_date(first)}" if first else "")
        return replace(found, why=f"{found.why}. {before}")
    return found


_PARTS = re.compile(r"\bapartados?\s+(\d{1,2}(?:\.?[ºª°])?(?:(?:\s*,\s*|\s+(?:y|e|a|al)\s+)\d{1,2}(?:\.?[ºª°])?)*)", re.I)


def _judged(w: Wording, paragraphs: set[str]) -> list[str]:
    """The notes on judgments about a wording, without those that name only other paragraphs. "Este artículo, salvo el apartado 4" names them all.
    The BOE often tells the same twice, below the paragraph and below the article: the first one is enough."""
    told: dict[tuple[frozenset[str], frozenset[str]], str] = {}
    for note in w.court:
        named: set[str] = set()
        if not re.search(r"\b(?:salvo|excep\w+|(?:este|del|el|al) (?:art[íi]culo|art\.|precepto)(?! \d))", note, re.I):
            for part in _PARTS.finditer(note):
                for span in re.split(r"\s*,\s*|\s+[ye]\s+", part[1]):
                    ends = [int(n) for n in re.findall(r"\d+", span)]
                    named |= {str(n) for n in range(ends[0], ends[-1] + 1)}
        if not (paragraphs and named) or paragraphs & named:
            told.setdefault((frozenset(passages.judgments(note)), frozenset(paragraphs & named)), note)
    return list(told.values())


_MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
_RULED_ON = re.compile(rf"\b\d{{1,3}}/(\d{{4}}), de (\d{{1,2}})\.?[ºo]? de ({'|'.join(_MONTHS)})\b", re.I)


def _of_other_words(note: str, w: Wording, wordings: list[Wording], same: Callable[[Wording], bool]) -> bool:
    """Whether a judgment was about words that a later law replaced: the BOE keeps the note below every later wording. same: whether a wording
    has the words in question."""
    days = [f"{m[1]}{_MONTHS.index(m[3].lower()) + 1:02d}{int(m[2]):02d}" for m in _RULED_ON.finditer(note)]
    if not days or w.begins <= (ruled := max(days)):
        return False
    then = [other for other in wordings if other.begins <= ruled and not other.undated]
    return bool(then) and not same(then[-1])


def _with_end(found: Finding, item: _Item, law: Law, days: dict[str, str]) -> Finding:
    """With the end of the act as a whole. The BOE does not write it into the articles, which look like the law of today: a quotation from a
    law that had ended was exact."""
    key = _article_of(law, item.cite.article, item)[0]
    ended = {name: why for name, day in days.items() if (why := law.out_of_force(day, key)).startswith("ACT NOT IN FORCE")}
    doubt = {name: why for name, day in days.items() if re.match(r"CHECK: (?:the )?act (?:has expired|repealed)", why := law.perhaps_over(day, key))}
    if found.kind == "unchecked" or not ended and not doubt:
        return found
    called = lambda names: ", ".join(f"{name} {_iso_date(days[name])}" for name in names)  # noqa: E731
    since = iso(next(iter(ended.values()), "")).partition("; BOE note: ")[0].removeprefix("ACT NOT IN FORCE ").strip("()")  # the note stands at the top
    own = "" if found.why == "in the writer's words" else found.why
    if len(ended) == len(days):
        return replace(found, kind="wrong", why=f"THE WHOLE LAW HAD ENDED on {called(ended)}: no longer in force {since}" + (f". Before that: {own}" if own else ""))
    end = [f"THE WHOLE LAW HAS ENDED, {since}: not in force on {called(ended)}"] if ended else []
    if not doubt:
        return replace(found, more=[*end, *found.more])
    why = f"LOOK FIRST: NOT CERTAIN that this was still the law on {called(doubt)}: {iso(next(iter(doubt.values()))).removeprefix('CHECK: ')[:400]}"
    return replace(found, kind="read" if found.kind == "exact" else found.kind, why=f"{found.why}. {why}" if found.kind == "wrong" else f"{why}. What is quoted is {own}" if found.kind == "exact" else f"{why}. {own}" if own else why, more=[*end, *([f"Claim: {item.claim[:SAID]}"] if found.kind == "exact" else []), *found.more])


def _with_court(found: Finding, item: _Item, law: Law, days: dict[str, str]) -> Finding:
    """With what a court said of this article. The BOE leaves the words that the Constitutional Court annulled in the text, and tells it in a note:
    a quotation of them is word for word, and no law."""
    found = _with_end(found, item, law, days)
    wordings = law.articles.get(_article_of(law, item.cite.article, item)[0], [])
    told: dict[str, list[str]] = {}
    for name, day in days.items():
        for w in _on(wordings, day):
            counts = _paragraphs(w.lines)
            within = {n for n, lines in counts.items() if any(_holds("\n".join(lines), q) for q in item.quotes)} if item.quotes else set()
            cited_one = item.cite.paragraph if item.cite.paragraph in counts else ""
            part = lambda of: _words("\n".join(_paragraphs(of.lines).get(cited_one, []) if cited_one else of.lines))  # noqa: E731, B023
            quoted = [q for q in item.quotes if _holds(w.text, q)]
            same = lambda then: any(_holds(then.text, q) for q in quoted) if quoted else SequenceMatcher(None, part(then), part(w), autojunk=False).ratio() > 0.9  # noqa: E731, B023
            for note in _judged(w, within or ({cited_one} if cited_one else set())):
                if not _of_other_words(note, w, wordings, same):
                    told.setdefault(note, []).append(name)
    if not told:
        return found
    more = [f"The BOE's note on it ({', '.join(f'{name} {_iso_date(days[name])}' for name in names)}): \"{note[:600]}\"" for note, names in list(told.items())[:4]]
    if found.kind not in ("exact", "read"):
        return replace(found, more=[*found.more, *more])
    first = f"LOOK FIRST: A COURT ANNULLED OR LIMITED A PART OF THIS ARTICLE, and its words still stand in the text: read the note. {'What is quoted is ' if found.kind == 'exact' else ''}"
    return replace(found, kind="read", why=(first + ("" if found.why == "in the writer's words" else found.why.removeprefix("LOOK FIRST: "))).rstrip(), more=[*more, *([] if found.more or found.kind == "read" else [f"Claim: {item.claim[:SAID]}"]), *found.more])


def _sentences(lines: list[str]) -> int:
    """How many sentences a paragraph can have at most: a full stop behind a number of a list is none, every other one may be."""
    without = (re.sub(r"(?:^\W*\d{1,2}[a-z]?\.(?=\s)|(?:(?<=[,;:] )|(?<= und )|(?<= oder ))\d{1,2}[a-z]?\.(?=\s[a-zäöü\d]))", " ", line) for line in lines)
    return len(re.findall(r"[.!?](?=[\"“”»)\]\d]*(?:\s|$))", " ".join(without)))


def _last_words(wordings: list[Wording], item: _Item) -> str:
    old = next((w for w in reversed(wordings) if not w.gone and not _GONE.match(" ".join(w.lines[1:] or w.lines))), None)
    return f"Before that it said: \"{_beside(item.claim, old.lines, 300)}\"" if old else ""


def _goes_on(item: _Item, wordings: Iterable[Wording]) -> _Item:
    """With the sentences that go on about the rule: those that share words with it. The others tell the facts of the case."""
    law = {cited.plain(word)[:6] for w in wordings for word in re.findall(r"[^\W\d_]{4,}", w.text)}
    about = [s for s in item.after if len({cited.plain(word)[:6] for word in re.findall(r"[^\W\d_]{4,}", s)} & law) >= 3]
    return replace(item, claim=" ".join([item.claim, *about]), after=[]) if about else item


def _own_words(item: _Item) -> bool:
    """Whether the sentence says more than that the article says this."""
    rest = item.claim
    for c in cited.laws(rest):
        rest = rest.replace(c.words, " ")
    return bool(_terms(rest))


# "sin perjuicio de" is not here: it keeps another right, and seldom takes anything back from the rule.
_EXCEPTION = re.compile(
    r"\b(?:salvo|excepto|a menos que|siempre que|unless|except|provided that|sauf|à moins que|à condition que|es sei denn|ausgenommen|(?:sofern|soweit) nicht|tranne|a meno che|exceto|tenzij|behalve)\b", re.I)
_NOT = re.compile(r"\b(?:no(?! obstante)|not|nunca|never|tampoco|nicht|kein\w*|ne|niet|geen)\b(?: \w+){0,2} ?$", re.I)


def _sentence(text: str, quote: str) -> tuple[str, str, str] | None:
    """What the sentence says before a quotation, in what it skips with [...], and after it. None when the words are not there."""
    spans = [(m.start(), m.end(), word) for m in re.finditer(r"\S+", text) if (word := "".join(_words(m[0])))]
    at, found = 0, []
    for part in (p for p in re.split(r"\[\s?(?:\.\.\.|…)\s?\]|\(\s?(?:\.\.\.|…)\s?\)|\.\.\.|…", quote) if _words(p)):
        words = _words(part)
        start = next((n for n in range(at, len(spans) - len(words) + 1) if [w for *_, w in spans[n : n + len(words)]] == words), None)
        if start is None:
            return None
        found.append((spans[start][0], spans[start + len(words) - 1][1]))
        at = start + len(words)
    if not found:
        return None
    ends = found[-1][1] - (len(text[: found[-1][1]]) - len(text[: found[-1][1]].rstrip(".;:,")))  # the sign behind the last word belongs to what follows
    from fazan import doubts

    head, rest = doubts.of_sentence(" ".join(text[: found[0][0]].split()) + " ", " ".join(text[ends:].split()))
    return head, " ".join(" ".join(text[b:a].split()) for (_, b), (a, _) in zip(found, found[1:])), rest


def _cut_off(quote: str, wordings: Iterable[Wording], item: _Item) -> str:
    """What an exact quotation leaves out of its sentence while the writer says nothing of it: a "no" before it, or the exception behind it.
    On one of the days is enough: an exception can be younger than the contract."""
    said = " ".join([item.claim, *item.after])
    there = {cited.plain(word)[:6] for word in re.findall(r"[^\W\d_]{5,}", " ".join([said, *item.quotes]))}
    told = ""
    for w in wordings:
        parts = _paragraphs(w.lines)
        lines = parts.get(item.cite.paragraph, w.lines) if item.cite.paragraph else w.lines
        found = next((f for text in ["\n".join(lines), w.text] if (f := _sentence(text, quote))), None)
        if not found:
            continue
        head, skipped, rest = found
        if (no := _NOT.search(head)) and not re.search(rf"\b{no[0].split()[0]}\b(?! obstante)[^.;]{{0,40}}\.\.\.", said, re.I):
            return f"THE LAW SAYS \"{no[0].strip()}\" JUST BEFORE THESE WORDS"
        for left, where in ((skipped, "THE PART LEFT OUT HAS AN EXCEPTION"), (rest, "THE SENTENCE GOES ON WITH AN EXCEPTION")):
            if (found_in := _EXCEPTION.search(left)) and not re.search(rf"\.\.\.[»”\"]?\s?,?\s?(?:y |o |and |or )?{_EXCEPTION.pattern}", said, re.I):
                exception = left[found_in.start() :]
                named = {cited.plain(word)[:6] for word in re.findall(r"[^\W\d_]{5,}", exception[len(found_in[0]) :][:90])}
                if not named or len(named & there) < 0.6 * len(named):  # else the writer tells it in own words
                    told = told or f"{where}: \"{exception[:220].strip()}\""
    return told


def _around(item: _Item, w: Wording) -> str:
    """The paragraph of an exact quotation, when it says more: what the writer builds on the words can be compared at once."""
    lines = _paragraphs(w.lines).get(item.cite.paragraph, w.lines)
    there = " ".join(" ".join(lines).split())
    if len(there) < sum(map(len, item.quotes)) + 60:
        return ""
    return f"Around it: {_beside(' '.join([*item.quotes, *item.quotes, item.claim]), lines, AROUND)}"


def _best(item: _Item, lines: list[str]) -> str:
    return f"The law: \"{_beside(item.claim, lines)}\""


_ARTICLE_WORD = re.compile(r"^(?:art[íi]culo|article|artikel|articolo|artigo|art\.?)\s+(?=\S)", re.I)


def _by_its_words(item: _Item, law: Law | None, days: dict[str, str]) -> _Item | str:
    """The item with the article that has the quoted words on one of the days, or had them once, or has the nearest. Or why there is none."""
    quote = item.quotes[0]
    if law is None or not law.whole and not law.unread:
        return "QUOTED WITHOUT AN ARTICLE, and this law is read here one article at a time: name the article, or compare the words yourself"
    if law.unread and not law.articles:
        return f"{law.id} could not be read: {law.unread.partition('ERROR: ')[2] or law.unread}"[:400]
    rules = {key: ws for key, ws in law.articles.items() if not _NO_RULE.match(key.partition("\t")[2] or key)}
    live = {key: [w for day in days.values() for w in _on(ws, day) if not w.over(day)] for key, ws in rules.items()}
    often = {key: sum(any(_holds(w.text, quote) for w in _on(ws, day) if not w.over(day)) for day in days.values()) for key, ws in rules.items() if any(_holds(w.text, quote) for w in ws)}
    if not often and any(_holds(w.text, quote) for key, ws in law.articles.items() if key not in rules for w in ws):
        return f"THESE WORDS STAND IN THE PREAMBLE of this law, which gives its reasons and is no rule. It is not changed when an article changes: \"{quote[:120]}\""
    near = None if often else _nearest(quote, ((key, w) for key, ws in live.items() for w in ws)) or _nearest(quote, ((key, w) for key, ws in rules.items() for w in ws))
    if item.other and near and near[0] < SURELY_NEAR:
        near = None
    if not often and not near:
        return "" if item.other else f"THESE WORDS STAND IN NO WORDING of this law, of today or of any day, and nothing in it is near them: \"{quote[:120]}\". Say where they come from"
    key = max(often, key=lambda key: often[key]) if often else near[1]
    title = key.partition("\t")[2] or key
    return replace(item, key=key, cite=replace(item.cite, article=_ARTICLE_WORD.sub("", title)))


_NO_RULE = re.compile(r"\[?(?:informaci[óo]n relacionada|pre[áa]mbulo|pr|exposici[óo]n|firma|fi|nota\w*|recitals?|t[íi]tulo|cap[íi]tulo|(?:sub)?secci[óo]n|libro)\b", re.I)


class Spell(NamedTuple):
    """A time in which the words were the law."""

    begins: str  # the day, as it is told: two days when the source does not say which of them counts for these words
    until: str  # until when and why, or "" when they still are the law
    first: Wording  # the wording that brought them
    start: str  # the day as YYYYMMDD: the later one of two
    ends: str = ""  # the last of the days on which they can have ended, as YYYYMMDD
    then: Wording | None = None  # the wording that came after them
    doubt: str = ""  # why a day is not certain


_MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
_EFFECTS = re.compile(rf"\b(?:efectos?|vigor|aplica\w*|aplicaci[óo]n)\b[^.;]{{0,40}}?\b(\d{{1,2}})\.?[ºo]? de ({'|'.join(_MONTHS)}) de (\d{{4}})", re.I)


def _begins(w: Wording, quote: str, here: Wording) -> tuple[str, str, str]:
    """(the day on which a wording begins for these words, as it is told; the same as YYYYMMDD; why it is not certain). A part of an article can
    have effect on another day than the rest: the note of the BOE says which, mostly by the number of the paragraph. here: the wording that has the words."""
    other = w.later if w.later > w.begins else w.earlier
    if not other:
        return _iso_date(w.begins), w.begins, ""
    within = {n for n, lines in _paragraphs(here.lines).items() if _holds("\n".join(lines), quote)}
    said = [(f"{m[3]}{_MONTHS.index(m[2].lower()) + 1:02d}{int(m[1]):02d}", {n for part in _PARTS.finditer(note) for n in re.findall(r"\d+", part[1])}, note)
            for note in w.notes if (w.by in note or not re.search(r"BOE-A-\d", note)) and (m := _EFFECTS.search(note))]
    mine = {day for day, named, _ in said if named & within}
    if len(mine) == 1:
        return _iso_date(day := mine.pop()), day, ""
    if within and said and all(named and not named & within for _, named, _ in said):
        return _iso_date(w.begins), w.begins, ""
    days = sorted((w.begins, other))
    return " or ".join(map(_iso_date, days)), days[1], f"a part of that change has effect on another day than the rest{f': {said[0][2][:300]}' if said else ''}"


def _spells(wordings: list[Wording], quote: str) -> list[Spell]:
    """Each time in which the words were the law: words can leave it and come back. The wordings stand in the order in which they were published:
    one that a later act replaced before it began never was the law. One without a day of its own ends nothing and begins nothing for certain."""
    ruled = [(n, w) for n, w in enumerate(wordings) if not w.undated and not any(later.begins <= w.begins for later in wordings[n + 1 :] if not later.undated)]
    out: list[Spell] = []
    begun: tuple[str, str, str, Wording] | None = None
    last = -1  # the place of the last wording that had the words

    def other(before: int) -> Wording | None:
        """Other words that were published in the meantime, for a day that the BOE does not give."""
        return next((w for w in wordings[last + 1 : before] if w.undated and not _holds(w.text, quote)), None)

    for n, w in ruled:
        if _holds(w.text, quote):
            begun, last = begun or (*_begins(w, quote, w), w), n
        elif begun:
            told, day, doubt = _begins(w, quote, wordings[last])
            when = f"until {told}" + (f", when {w.by} changed them" if w.by else "")
            if loose := other(n):
                when = f"until a day that the BOE does not give: {loose.by or 'an act'} published other words on {_iso_date(loose.begins)}, and {w.by or 'another act'} changed them on {told} at the latest"
            out.append(Spell(begun[0], when, begun[3], begun[1], day, w, "; ".join(filter(None, [begun[2], doubt, "the BOE gives no day for a change in between" if loose else ""]))))
            begun = None
    if begun:
        ends = wordings[last]._ends()
        when = "" if not ends else f"until {_iso_date(ends[0])}, when the article was removed" if len(ends) == 1 else f"until the article was removed, between {_iso_date(ends[0])} and {_iso_date(ends[-1])}"
        doubt = begun[2]
        if not ends and (loose := other(len(wordings))):
            when = f"until a change published on {_iso_date(loose.begins)}, whose first day the BOE does not give" + (f" ({loose.by})" if loose.by else "")
            return [*out, Spell(begun[0], when, begun[3], begun[1], loose.begins, loose, "; ".join(filter(None, [doubt, "the BOE gives no day from which the change is the law"])))]
        out.append(Spell(begun[0], when, begun[3], begun[1], ends[-1] if ends else "", None, doubt))
    return out


def _never(past: list[Wording]) -> str:
    """What is told of words that stood in a wording, and were the law on no day that the source gives."""
    w = past[0]
    if all(w.undated for w in past):
        return f"stood in a wording that {w.by or 'an act'} published on {_iso_date(w.begins)}, and the BOE gives no day from which it was the law"
    return f"stood in a wording of {_iso_date(w.begins)} that another one replaced before it began, or on its first day"


def _told_spells(spells: list[Spell]) -> str:
    return ", and ".join(f"from {begins} {until}" if until else f"since {begins}" for begins, until, *_ in spells)


def _quoted(quote: str, claim: str, c: cited.Cited, law: Law, key: str, live: dict[str, list[Wording]], days: dict[str, str], shown_days: Callable[[Iterable[str]], str]) -> tuple[str, str, list[str]]:
    """(kind, why, more) for one quotation."""
    has = {name: next((w for w in reversed(ws) if _holds(w.text, quote)), None) for name, ws in live.items()}
    good = [name for name, w in has.items() if w]
    if len(good) == len(days):
        # No doubt where the words stand in each wording that can be the law of the day.
        doubt = next((why for name, ws in live.items() for w in reversed(ws) if (why := w.doubt(days[name])) and (len(ws) == 1 or not all(_holds(other.text, quote) for other in ws))), "")
        wrong_paragraph = ""
        if c.paragraph and (counts := _paragraphs(has[good[0]].lines)) and c.paragraph in counts and not _holds("\n".join(counts[c.paragraph]), quote):
            stands = [n for n, lines in counts.items() if _holds("\n".join(lines), quote)]
            if stands:
                wrong_paragraph = f"THE WORDS STAND IN {'ANOTHER PARAGRAPH' if counts.doubt else f'PARAGRAPH {stands[0]}'}, not {c.paragraph}"
        if wrong_paragraph:
            return "wrong", wrong_paragraph, []
        try:
            quotes.not_corrected(quote, quotes.corrected_pairs(law.corrected), law.corrected)
        except quotes.Superseded:
            return "wrong", "A CORRIGENDUM REPLACED THESE WORDS: the act was printed with a mistake", [f"The correction: {' '.join(law.corrected[law.corrected.index('### CORRIGENDUM') :].split())[:600]}"]
        since = _since(law.articles[key], has[good[-1]], quote)
        if doubt:
            other = next((w for ws in live.values() for w in ws if not _holds(w.text, quote)), None)
            return "read", f"LOOK FIRST: NOT CERTAIN FOR THE DAY: {doubt}. What is quoted is word for word, {since}", [f"The other wording of that day ({other.since()}): \"{_beside(quote, other.lines, 400)}\""] if other else []
        return "exact", f"word for word, {since}", []
    cut = quote if len(quote) < 90 else quote[:87] + "..."
    if good:
        bad = [name for name in days if name not in good]
        other = next((live[n][-1] for n in bad if n in live), None)
        near = _nearest(quote, [(key, other)]) if other else None
        spells = _spells(law.articles[key], quote) if law.dated else []
        told = _told_spells(spells) if len(spells) > 1 else _since(law.articles[key], has[good[0]], quote) + (f"; the law {spells[0].until}" if spells and spells[0].until else "")
        return "wrong", f"DEPENDS ON THE DATE: \"{cut}\" is the law on {shown_days(good)} ({told}), and not on {shown_days(bad)}", [
            f"On {shown_days([bad[0]])} ({_since(law.articles[key], other, near[4])}): \"{near[4]}\"" if near else f"On {shown_days([bad[0]])} it said: \"{_beside(quote, other.lines, 400)}\"" if other else "On that day the article was not in force"]
    past = [w for w in law.articles[key] if _holds(w.text, quote)]
    now = next(iter(live.values()))[-1]
    if past:
        near = _nearest(quote, [(key, now)])
        spells = _spells(law.articles[key], quote)
        said = f"was the law {_told_spells(spells)}" if past[0].begins and spells else _never(past) if past[0].begins else f"was the law on {', '.join(map(_iso_date, past[0].days))}"
        return "wrong", f"WORDS OF ANOTHER DATE: \"{cut}\" {said}, not on {shown_days(days)}", [
            f"The law on {shown_days(list(live)[:1])} ({_since(law.articles[key], now, near[4] if near else now.text)}): \"{near[4] if near else _beside(quote, now.lines, 400)}\""]
    if law.whole:
        others = [(name, w) for name, ws in law.articles.items() if name != key for day in days.values() for w in _on(ws, day)]
        if where := [(name, w) for name, w in others if _holds(w.text, quote)]:
            part = next((n for n, lines in _paragraphs(where[0][1].lines).items() if _holds("\n".join(lines), quote)), "")
            return "wrong", f"WRONG ARTICLE: \"{cut}\" stands in {' and '.join(dict.fromkeys(n.partition('\t')[2] for n, _ in where))[:120]} of this act" + (f", paragraph {part}" if part else ""), [
                f"{' '.join(where[0][1].lines[0].split())[:120]} / the article cited: {' '.join(now.lines[0].split())[:120]}"]
    near = {name: found for name, ws in live.items() if (found := _nearest(quote, [(key, w) for w in ws]))}
    if near:
        best = max(near.values(), key=lambda f: f[0])
        said: dict[str, list[str]] = {}
        for name, found in near.items():
            said.setdefault(f"({_since(law.articles[key], found[2], found[4])}): \"{found[4][:600]}\"", []).append(name)
        return "wrong", f"NOT WORD FOR WORD: {'; '.join(best[3][:5])}", [f"The law on {shown_days(names)} {words}" for words, names in said.items()]
    if law.whole and (far := _nearest(quote, others)):
        return "wrong", f"NOT IN THIS ARTICLE, and word for word in no other. The nearest words stand in {far[1].partition('\t')[2]}", [
            f"The article cited ({_since(law.articles[key], now, now.text)}): \"{_beside(f'{quote} {claim}', _paragraphs(now.lines).get(c.paragraph, now.lines), 500)}\"", f"The nearest: \"{far[4][:300]}\""]
    if language(quote) != language(now.text):
        return "read", "QUOTED IN ANOTHER LANGUAGE than this text of the law: a translation cannot be compared word for word", [f"The law: \"{_beside(quote, now.lines)}\""]
    return "wrong", f"THESE WORDS ARE NOT THERE: \"{cut}\"", [f"The article ({now.since()}): \"{_beside(quote, now.lines, 500)}\""]


def _in_own_words(item: _Item, live: dict[str, list[Wording]], wordings: list[Wording], say: Any, shown_days: Any, notes: list[str], quoted: bool) -> Finding:
    """The law beside what the writer says of it. Numbers that the article does not have are named first: they are the usual mistake."""
    shown: dict[str, list[str]] = {}
    for name, ws in live.items():
        for w in ws:
            lines = _paragraphs(w.lines).get(item.cite.paragraph, w.lines) if item.cite.paragraph else w.lines
            shown.setdefault(_beside(item.claim, lines, letters=_letters(item.cite, item.claim)), []).append(name)
    terms = _terms(re.sub(r"\b\d{1,2} de \w+ de \d{4}\b|\b\d{4}-\d\d-\d\d\b", " ", item.claim))
    flags = []
    whole = {words: _terms(" ".join(x for n in names for w in live[n] for x in w.lines)) for words, names in shown.items()}
    for words, names in shown.items():
        there, every = _terms(words), whole[words]
        for term, said in terms.items():
            if term not in every and (then := [n for other, ns in shown.items() if term in whole[other] for n in ns]):  # the day decides, and the figure is no mistake by itself
                same = [s for t, s in there.items() if t[1] == term[1]]
                flags.append(f"{said!r} is in the law on {shown_days(then)}, and not on {shown_days(names)}" + (f", which has {', '.join(map(repr, same[:4]))}" if same else ""))
            elif term not in there and (same := [s for t, s in there.items() if t[1] == term[1]]):
                flags.append(f"{said!r} is not in this passage, which has {', '.join(map(repr, same[:4]))}" + ("; another part of the article has it" if term in every else ""))
            elif term not in every:
                flags.append(f"{said!r} is not in this article")
    flag = "LOOK FIRST: " + "; ".join(dict.fromkeys(flags)) if flags else "the quotation is exact; the rest is in the writer's words" if quoted else "in the writer's words"
    more = [f"Claim: {item.claim[:SAID]}{'...' if len(item.claim) > SAID else ''}"]
    (first, names), *others = shown.items()
    more.append(f"Law{f' on {shown_days(names)}' if others else ''} ({_since(wordings, live[names[0]][-1], first)}): {first}")
    for words, names in others:  # only what is different on the other days, when most of it is the same
        changes = [(a, b) for a, b in _changed(first, words)]
        size = sum(len(a) + len(b) for a, b in changes)
        where = f"Law on {shown_days(names)} ({_since(wordings, live[names[0]][-1], words)}): "
        more.append(where + (words if size > len(words) / 2 else "the same, but " + "; ".join(f"{a[:160] or '(nothing)'!r} is {b[:160] or '(nothing)'!r}" for a, b in changes[:6])))
    return say("read", flag, *more, *notes)


def _changed(old: str, new: str) -> list[tuple[str, str]]:
    a, b = old.split(), new.split()
    return [(" ".join(a[i:j]), " ".join(b[k:l])) for op, i, j, k, l in SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op != "equal"]


# ---------------- what limits the rule at another place of the act ----------------

_LIMITS = re.compile(
    r"\b(?:no obstante|sin perjuicio|salvo|excepto|a excepci[oó]n|en ning[uú]n caso|podr[aá]n? (?:acordar|pactar|convenir|excluir)|(?:se )?exclu(?:ye|yen|ida|idas|ido|idos)\b|no (?:se |les? |ser[aá]n? |resultar[aá]n? |determinar[aá]|proceder[aá]|afectar[aá]|impedir[aá]|perjudicar[aá]|habr[aá]|es |son ))"
    r"|\b(?:however|notwithstanding|unless|except|without prejudice|by way of derogation|(?:shall|does|do|is|are|need) not|no such)\b"
    r"|\b(?:es sei denn|ausgenommen|abweichend|unberührt|jedoch|(?:gilt|gelten|findet|finden|ist|sind|kann|können|darf)\b[^.;]{0,80}?\b(?:nicht|kein\w*))\b", re.I)
_STRONG = re.compile(r"no (?:se |ser[aá]n? |resultar[aá]n? )(?:de )?aplic|no (?:ser[aá]n? |resultar[aá]n? )de aplicaci[oó]n|no determinar|podr[aá]n? (?:acordar|pactar|convenir|excluir)|exclu(?:ye|yen|id[ao]s?)\b|shall not apply|does not apply|do not apply|by way of derogation|(?:nicht|keine) an(?:zu)?wend|abweichend", re.I)


def _named_in(c: cited.Cited, act: str) -> re.Pattern[str]:
    """Finds the article cited in the words of another article of its own act."""
    number = re.escape(c.article).replace("\\ ", r"\s?") + (r"(?!\s\d)" if c.article.endswith("bis") else "")  # "§§ 27 bis 30" is a range
    others = r"(?:\d+[\w.()ºª]*(?:,|\s(?:y|e|o|u|a|al|and|or|to|und|bis|oder)\b|\s)\s*)*"
    foreign = r"(?![\w.()ºª, ]{0,24}\b(?:de la|del|of|der|des)\s(?!present|this|dies)(?:the\s)?(?:Ley|Real|C[oó]digo|Reglamento|Directiva|Directive|Regulation|Decision|Treaty|Tratado|Gesetz|Constituci))"
    return re.compile(rf"(?:\bart(?:[ií]culos?|icles?|s?\.)\s|§§?\s?){others}(?<![\d./]){number}(?![\d/]|[a-z]\b|\s?(?:bis|ter|qu[aá]ter|quinquies)\b(?!\s\d)){foreign}", re.I)


def _limits(item: _Item, law: Law, found: Finding, days: dict[str, str]) -> Finding:
    """The finding with the sentences that take something back from the rule and were not shown: of the same article, when they speak of what the
    writer speaks of, and of other articles of the act that name this one. Who quotes a paragraph word for word has not read them."""
    if found.kind not in ("read", "exact") or not (key := _article_of(law, item.cite.article, item)[0]):
        return found
    shown = " ".join(_words(" ".join([*item.quotes, *found.more])))
    telling = lambda text: {cited.plain(w)[:6] for w in re.findall(r"[^\W\d_]{5,}", text)}  # noqa: E731
    asked = telling(" ".join([item.claim, *item.quotes, *item.after]))
    titled = lambda w: not w.lines or not re.search(r"[.;:]$", w.lines[0].rstrip()) or re.match(r"art|§|sec", w.lines[0].strip(), re.I)  # noqa: E731  # or its first line is a paragraph
    parts = lambda w: [s.strip() for line in (w.lines[1:] or w.lines if titled(w) else w.lines) for s in re.split(r"(?<=[.;])\s+(?=[A-ZÁÉÍÓÚÄÖÜ(])", line) if s.strip()]  # noqa: E731
    now = lambda name: list({id(w): w for day in days.values() for w in _on(law.articles[name], day) if not w.over(day)}.values())  # noqa: E731
    fresh = lambda s: " ".join(_words(s)) not in shown  # noqa: E731
    names = _named_in(item.cite, law.id)
    told: list[tuple[float, str]] = []
    own = [s for w in now(key) for s in parts(w)]
    often = {word: sum(word in telling(s) for s in own) for word in asked}
    for s in dict.fromkeys(own):
        same = {word for word in asked & telling(s) if often[word] <= max(2, len(own) / 4)}
        if _LIMITS.search(s) and fresh(s) and len(same) >= (2 if _STRONG.search(s) else 4):
            told.append((len(same) + 2 * bool(_STRONG.search(s)), f"Elsewhere in this article: \"{_cut(s, asked)}\""))
    if law.whole:
        for name in law.articles:
            if name != key:
                for s in dict.fromkeys(s for w in now(name) for s in parts(w)):
                    if names.search(s) and _STRONG.search(s) and fresh(s):
                        told.append((len(asked & telling(s)) / 2 + 2, f"{name.partition('\t')[2]} names this one: \"{_cut(s, asked, names)}\""))
    best = [text for _, text in sorted(told, key=lambda x: -x[0])[:2]]
    return replace(found, more=[*found.more, *best]) if best else found


def _cut(sentence: str, asked: set[str], names: re.Pattern[str] | None = None) -> str:
    """A long sentence around the words that limit, or that name the article."""
    sentence = " ".join(sentence.split())
    if len(sentence) <= ELSEWHERE:
        return sentence
    at = m.start() if (m := (names or _LIMITS).search(sentence)) else 0
    start = max(0, min(at - ELSEWHERE // 2, len(sentence) - ELSEWHERE))
    start = sentence.rfind(" ", 0, start) + 1 if start else 0
    return ("[...] " if start else "") + sentence[start : start + ELSEWHERE].rsplit(" ", 1)[0] + " [...]"


# ---------------- judgments ----------------


_SUBJECT = re.compile(r"\bEn (?:el|la|los|las) (?:recursos?|cuesti[oó]n|cuestiones|conflictos?|impugnaci[oó]n)\b|\(?Reference for a preliminary ruling|\bREQUEST for a preliminary ruling|\bAPPEAL (?:under|pursuant)|\bACTION (?:for|under)|Petici[oó]n de decisi[oó]n prejudicial|Procedimiento prejudicial")


# How each court begins its ruling. A reader of Fazan gives it a heading of its own, or the court has fixed words for it. In all other texts nothing is
# taken for a ruling: "on those grounds" can stand in a dissent, in what a party asks for, and in the words of another judgment.
_RULING = re.compile(r"^## (?:Fallo|Tenor|Ruling|Dispositif|Operative part)\b[^\n]*$", re.M)
_RULING_OF = {
    "hudoc": re.compile(r"^\W*(?:(?:FOR THESE REASONS,? THE COURT|PAR CES MOTIFS,? LA COUR)\b(?:,? (?:UNANIMOUSLY|À L[’']UNANIMITÉ)\b)?|For these reasons, the Court, (?:unanimously|by a majority)\b|Par ces motifs, la Cour, à (?:l[’']unanimité|la majorité)\b)", re.M),
    "eu": re.compile(  # the court itself has to be named: a party has its own grounds
        r"^\W*(?:On (?:those|these) grounds,?\s+the\s(?:general\s|first\sinstance\s)?(?:court|president|vice-president|civil\sservice\stribunal)\b[^:]{0,900}?(?:\bhereby\b[^:\n]{0,60}(?::|\n)|\b(?:rules|orders|declares)(?:\sas\sfollows)?\s?:)"
        r"|En virtud de todo lo expuesto,?\s+(?:el\s(?:tribunal|presidente|vicepresidente)|la\svicepresidenta)\b[^:]{0,900}?\b(?:declara|decide|resuelve)\b[^:\n]{0,60}:"
        r"|Par ces motifs,?\s+(?:la\scour|le\s(?:tribunal|pr[ée]sident|vice-pr[ée]sident))\b[^:]{0,900}?\b(?:dit pour droit|d[ée]clare|arr[êe]te|ordonne|d[ée]cide)\b[^:\n]{0,60}:"
        r"|Aus diesen Gr[üu]nden\s+(?:hat|haben|beschließt|erlässt)\s[^:]{0,900}?\b(?:erkannt|entschieden|beschlossen)\b[^:\n]{0,60}:)", re.M | re.I),
}
_OPINION = re.compile(r"^\W*(?:JOINT |PARTLY |PARTIALLY |SEPARATE )*(?:(?:DIS|CON)S?[A-Z]+(?:ING|ANTE)? OPINIONS?|OPINION)\b|^\W*OPINION (?:DISSIDENTE|CONCORDANTE|EN PARTIE)", re.M)
_RULED_END = re.compile(r"^(?:## |\W*(?:Done in |Publíquese |Dada en |Fait en |\[?Signatures?\b|\[?Firmas?\b|Delivered in open court))", re.M | re.I)


# The act whose meaning was asked for, with all its dates and the acts it changed, before the answer itself.
_PREFACE = re.compile(
    r"^(?P<act>.{0,100}?\d/\d+(?:/\w+)?|.{20,110}?)(?=[ ,]).{60,}? (?=(?:must|is to|are to) be interpreted |deben? interpretarse |doi(?:t|vent) être interprétée?s? |(?:ist|sind) dahin(?:gehend)? auszulegen)", re.S
)


def _ruled(body: str, beside: str, source: str = "") -> str:
    """What the court decided, in its own words: a judgment is often cited for the opposite. Its first words tell only what was asked."""
    if part := _RULING.search(body):
        start = part.end()
    elif source in _RULING_OF and (found := list(_RULING_OF[source].finditer(body))):
        first = next((m.start() for m in _OPINION.finditer(body, found[0].end())), len(body))  # the opinions of single judges stand behind the ruling
        start = [m for m in found if m.start() < first][-1].end()
    else:
        return ""
    end = m.start() if (m := _RULED_END.search(body, start + 1)) else len(body)
    if single := _OPINION.search(body, start, end):
        end = single.start()
    said = re.sub(r"\A.{0,400}?\b(?:ha decidido|ha resuelto)\b\s*:?", "", body[start:end], flags=re.S).lstrip(" ,:")
    lines = []
    for line in (" ".join(raw.split()) for raw in said.splitlines() if re.search(r"[^\W\d_]{3}", raw)):
        line = _PREFACE.sub(r"\g<act> [...] ", line)
        lines.append(f"{line[:180].rsplit(' ', 1)[0]} [...] {line[-100:].partition(' ')[2]}" if len(line) > 420 and line.endswith(":") else line)
    return _beside(beside, lines, RULED) if lines else ""


def _named_case(j: cited.Judgment, records: list[dict[str, Any]], run: Run, out: Path) -> tuple[dict[str, Any] | None, Call | None]:
    """(the case of the European Court of Human Rights that the text names, its judgment). The search gives summaries and press releases too, and a
    case can have a judgment of a Chamber and one of the Grand Chamber: the day in the text says which."""
    who, _, state = j.command[2].rpartition(" v. ")
    cases = [r for r in records if str(r.get("itemid", "")).startswith("001-")]
    names = [w for w in re.findall(r"[^\W\d_]{3,}", cited.plain(who)) if w not in _COMMON]
    if who:
        initials = lambda s: re.sub(r"\W", "", re.sub(r"\s(?:and|et) (?:others?|autres?)$", "", cited.plain(s).strip()))  # noqa: E731  # "M.S.S.", "A, B and C"

        def same(r: dict[str, Any]) -> bool:
            applicant, _, against = re.sub(r"^(?:case of|affaire) ", "", cited.plain(str(r.get("docname") or ""))).replace(" c. ", " v. ").partition(" v. ")
            if not any(name in against for name in cited.state_names(state)):
                return False
            return all(re.search(rf"\b{w}", applicant) for w in names) if names else initials(who) == initials(applicant)

        cases = [r for r in cases if same(r)]
    days = {*_law.dates_in(j.beside), *_law.us_dates(j.beside), *_law.numeric_dates(j.beside, day_first=True), *_law.numeric_dates(j.beside, day_first=False)}
    of_day = lambda r: str(r.get("kpdate") or "")[:10].replace("-", "") in days  # noqa: E731
    if not cases or who and not names and len({r.get("appno") for r in cases}) > 1 and not any(map(of_day, cases)):  # which "X v. France"?
        return None, None
    best = sorted(cases, key=lambda r: (not of_day(r), "JUD" not in str(r.get("ecli") or ""), str(r.get("importance") or "9")))[0]
    return best, run(["hudoc", "text", str(best["itemid"])], out=out)


def _decision(j: cited.Judgment, out: Path, run: Run, said_there: Iterable[str] = ()) -> Finding:
    say = lambda kind, why, *more: Finding(kind, "", j.words, why, [m for m in more if m])  # noqa: E731
    if not j.command:
        return say("unchecked", "no source that Fazan may ask has this court. Look it up at the court's own site: this says nothing on whether it exists")
    got = run(list(j.command), **({} if j.command[1:2] == ("search",) else {"out": out}))
    said = [line.partition("] ")[2] for line in got.said]
    by_name = j.command[:2] == ("hudoc", "search") and not j.command[2].startswith("appno:")
    if got.code == EXIT_NOT_FOUND and not by_name:
        return say("wrong", f"NO SUCH DECISION FOUND: {(got.error.partition('ERROR: ')[2] or got.error)[:300]}", f"Around it: {j.beside[:260]}")
    case, text = _named_case(j, got.records, run, out) if j.command[:2] == ("hudoc", "search") else (None, None)
    if by_name and not case and got.code in (0, EXIT_NOT_FOUND):
        return say("unchecked", "named without a number, and the Court's search finds no case of this name in English. Look it up: fazan law hudoc search NAME")
    if got.code or not got.records:
        return say("unchecked", f"it could not be asked: {(got.error.partition('ERROR: ')[2] or got.error)[:260]}")
    record = {**(case or got.records[-1]), **({"path": text.records[-1]["path"]} if text and not text.code and text.records else {})}
    if record.get("path"):
        body = read_source(Path(record["path"]))[0]
    else:  # a search result
        body = ""
    title = str(record.get("title") or record.get("docname") or record.get("parties") or "")
    day = str(record.get("decision_date") or record.get("date") or str(record.get("kpdate") or "")[:10] or record.get("version_or_as_of") or "")
    about = " ".join(re.sub(r"^#.*$", " ", body, flags=re.M).split())
    if not title and (m := re.search(r"\b(?:in the (?:proceedings|procedure|case)(?: brought by)?|en el (?:procedimiento|litigio|asunto) entre|en los procedimientos entre):? (.{4,160}?)(?:,? (?:THE COURT|EL TRIBUNAL|interveners?|con intervenci[oó]n|joined parties|en el que interviene)|$)", about[:12000])):
        title = m[1].strip(" ,")
    if subject := _SUBJECT.search(about[:5000]):  # behind the names of the judges
        about = about[subject.start() :]
    first = f"{title}{f', {day}' if re.match(r'\d{4}', day) else ''}".strip(", ")
    if inside := next((s for s in said if s.startswith("no case begins on page")), ""):
        return say("wrong", f"NO CASE BEGINS THERE: {inside}", f"That one is {first}", f"Around it: {j.beside[:260]}")
    if other := _other_name(j, f"{title} {about[:600]}"):
        return say("wrong", f"ANOTHER CASE STANDS THERE: the text calls it {other!r}", f"There: {first}", f"It begins: {about[:260]}" if about else "")
    later = next((s for s in said if re.match(r"WARNING: (?:a later decision|.*(?:overruled|reversed|vacated) by)", s)), "")
    ruled = _ruled(body, j.beside, j.command[0])
    missing = [q for q in said_there if body and not _holds(body, q)]
    other = [q for q in missing if language(q) != language(body[:20000])]  # a translation cannot be compared
    quoted = next((f"LOOK FIRST: THESE WORDS ARE NOT in the text of this judgment as its source gives it: \"{q[:120]}\". " for q in missing if q not in other), "")
    quoted = quoted or ("the words quoted stand in it. " if said_there and body and not missing else "QUOTED IN ANOTHER LANGUAGE than this text of the judgment. " if other else "")
    return say("read", f"{quoted}it exists. Is it the case, the day and the subject the text says{', and did the court decide what the text says' if ruled else ''}?", f"Text: {j.beside[:SAID]}", f"There: {first or about[:200]}",
               f"It begins: {about[: 260 if ruled else 420]}" if about and not record.get("parties") else "", f"It decided: {ruled}" if ruled else "", later[:260])


_PARTIES = re.compile(r"(?P<a>(?:[A-Z][\w.'’&-]*,?\s(?:(?:of|the|de|and|&|ex|rel\.|in|for|et|al\.)\s)*){1,7})(?P<v>vs?\.?|c\.|gegen|contra)\s(?P<b>(?:[A-Z][\w.'’&-]*,?\s?(?:(?:of|the|de|and|&|et|al\.)\s)*){1,7})$")
_COMMON = frozenset("the and inc ltd llc corp company state states united people commission case see also in re ex rel city county department board no versus others et al of for airlines bank".split())


def _other_name(j: cited.Judgment, there: str) -> str:
    """The parties as the text names them right before the number, when not one of their names is in the decision that bears it."""
    before = re.split(r"[;:(]|\.\s(?=[A-Z][a-z]+\s[a-z])", j.before)[-1].strip(" ,\"“”*_")
    m = _PARTIES.search(before.removeprefix("See ").removeprefix("Case ") + " ") or _PARTIES.search(before)
    if not m:
        return ""
    names = {w for w in re.findall(r"[^\W\d_]{3,}", cited.plain(f"{m['a']} {m['b']}")) if w not in _COMMON}
    held = cited.plain(there)
    return "" if not names or any(re.search(rf"\b{w}", held) for w in names) else f"{m['a'].strip()} {m['v']} {m['b'].strip()}"


# ---------------- the whole ----------------


def number_of(act: cited.Act, text: str, run: Run) -> tuple[str, str]:
    """(number of a Spanish act in the BOE, or "" and why) for "Ley 29/1994". Regions count their laws too, so the words behind it decide."""
    kind, _, number = act.number.rpartition(" ")
    if len(number.partition("/")[2]) == 2:
        number = f"{number.partition('/')[0]}/{'19' if int(number[-2:]) > 50 else '20'}{number[-2:]}"
    got = run(["boe", "search", "--raw", f'numero_oficial:"{number}"', "--limit", "60"])
    if got.code:
        return "", (got.error.partition("ERROR: ")[2] or got.error)[:200]
    plain = lambda s: cited.plain(s).replace("-", " ")  # noqa: E731
    same = [r for r in got.records if plain(r["titulo"]).startswith(plain(f"{kind} {number}"))]
    if len(same) > 1:
        words = lambda s: {w[:6] for w in re.findall(r"[^\W\d_]{4,}|\b\d{1,2}(?= de )", plain(s))}  # noqa: E731
        block = text.rfind("\n", 0, act.start) + 1
        beside = words(f"{text[max(block, act.start - 60) : act.start]} {text[act.end : act.end + 200].partition(chr(10))[0]}")
        score = {r["id"]: len(beside & words(f"{r['titulo'].partition(number)[2]} {r.get('departamento') or ''}")) for r in same}
        best = [r for r in same if score[r["id"]] == max(score.values())]
        state = [r for r in best if r.get("ambito") == "Estatal"]  # who means the law of a region says so
        same = state if len(best) > 1 and len(state) == 1 else best
    if len(same) == 1:
        return same[0]["id"], ""
    return "", f"{len(same)} laws bear this number: " + "; ".join(f"{r['id']} {r['titulo'][:70]}" for r in same[:4]) if same else f"the BOE's consolidated laws have no {act.number}"


def audit(text: str, days: dict[str, str], folder: Path, run: Run, known: dict[str, str] | None = None) -> list[Finding]:
    """What is found about each citation of the text. days: name -> YYYYMMDD, with "today"."""
    courts = cited.judgments(text)
    items, alone, ruled = _items(text, known or {}, courts)
    mentioned = days_in(text, days["today"]) if len(days) == 1 else []
    out = folder / "sources"
    lang = language(text)
    findings: list[tuple[int, Finding]] = []
    with run_cache(), ThreadPoolExecutor(6) as pool:
        numbers = {a.number: a for a in [*(i.cite.act for i in items if i.cite.act), *alone] if not a.id}
        solved = dict(zip(numbers, pool.map(with_ctx(lambda a: number_of(a, text, run)), numbers.values())))
        act_id = lambda a: a.id or solved[a.number][0]  # noqa: E731
        wanted: dict[str, list[str]] = {}
        for item in items:
            if item.cite.act and (number := act_id(item.cite.act)) and (item.cite.article or (place := recognise(number)) and place.source in ("boe", "eu")):
                wanted.setdefault(number, []).append(item.cite.article)

        def load(number: str) -> Law:
            place = recognise(number)
            if not place:
                return Law(number, unread=f"{number} is not the number of a law that Fazan reads")
            if place.source == "boe":
                return _spain(number, out, run)
            if place.source == "eu":
                return _eu(number, lang, days | {d: d for d in mentioned[-MENTIONED:]}, out, run)
            return _elsewhere(number, list(dict.fromkeys(wanted[number])), days, out, run)

        reading = {number: pool.submit(with_ctx(load), number) for number in wanted}
        decided = [(j, pool.submit(with_ctx(_decision), j, out, run, ruled.get(j.start, []))) for j in courts]
        laws = {number: f.result() for number, f in reading.items()}
        for item in items:
            act = item.cite.act
            if not act:
                findings.append((item.cite.start, Finding("unchecked", item.place, item.cite.words, f"{f'THE ACT IS NOT KNOWN HERE by the name {item.cite.of!r}' if item.cite.of else 'NO ACT NAMED with it that is recognised here'}. Say which one: --act \"{item.cite.of or 'its name in the text'}=NUMBER\"")))
            elif not (number := act_id(act)):
                findings.append((item.cite.start, Finding("unchecked", item.place, item.cite.words[:140], f"{solved[act.number][1]}. Say which one: --act \"{act.words}=BOE-A-...\"")))
            else:
                if not item.cite.article:
                    found = _by_its_words(item, laws.get(number), days)
                    if not found:  # words of a contract or a letter
                        findings.append((act.start, Finding("named", _place(text, act.start), act.words, f"named without an article, so nothing of it was compared ({number})")))
                        continue
                    if isinstance(found, str):
                        findings.append((item.cite.start, Finding("unchecked", item.place, f"{item.cite.words[:110]} [{number}]", found)))
                        continue
                    told = _limits(found, laws[number], _older(found, laws[number], _with_court(_check(found, laws[number], days), found, laws[number], days), days["today"], mentioned), days)
                    if item.other and "NOT WORD FOR WORD" in told.why:
                        told = replace(told, kind="read", why=f"LOOK FIRST: ARE THESE WORDS OF THE LAW, or of the other text that the sentence names? If of the law: {told.why}", more=[f"Text: {item.claim[:SAID]}", *told.more])
                    findings.append((item.cite.start, replace(told, why=f"{told.why}. The text names no article: this is {found.key.partition(chr(9))[2] or found.key}")))
                    continue
                findings.append((item.cite.start, _limits(item, laws[number], _older(item, laws[number], _with_court(_check(item, laws[number], days), item, laws[number], days), days["today"], mentioned), days)))
        for j, f in decided:
            found = f.result()
            found.place = _place(text, j.start)
            findings.append((j.start, found))
    for act in alone:
        number = act_id(act)
        why = f"named without an article, so nothing of it was compared{f' ({number})' if number else ''}" if number else solved[act.number][1]
        findings.append((act.start, Finding("unchecked" if not number else "named", _place(text, act.start), act.words, why)))
    for law in laws.values():
        findings += [(0, Finding("note", "", law.id, note)) for note in law.notes]
    return [f for _, f in sorted(findings, key=lambda pair: pair[0])]


_TITLES = {
    "wrong": "WRONG, by program:", "unchecked": "NOT CHECKED, look yourself:",
    "read": "IN THE WRITER'S WORDS: compare each claim with the law beside it. Nothing was found against it unless it says LOOK FIRST:", "exact": "EXACT:",
}


def report(findings: list[Finding], days: dict[str, str], folder: Path) -> list[str]:
    """The lines to print, the faults first."""
    by = {kind: [f for f in findings if f.kind == kind] for kind in ("wrong", "read", "unchecked", "exact", "named", "note")}
    count = sum(len(by[k]) for k in ("wrong", "read", "unchecked", "exact"))
    out = [f"{count} citations of law and judgments found: {len(by['wrong'])} wrong, {len(by['read'])} for you to compare, {len(by['unchecked'])} not checked, {len(by['exact'])} exact. Read on {', '.join(f'{n} {_iso_date(d)}' if n != _iso_date(d) else n for n, d in days.items())}"]
    if len(days) == 1:
        out.append("No date of the case was given, so this is the law of today. Where the words are newer than a day in the text, it says so. To read the law of a day add it: signed=2019-02-10")
    out += [f"LOOK AT THIS: {f.what}: {f.why}" for f in by["note"]]
    for kind in ("wrong", "unchecked"):
        if by[kind]:
            out += ["", _TITLES[kind]]
            for f in by[kind]:
                out += [f"* {f.place}: {f.what}", f"  {f.why}", *(f"  {m}" for m in f.more)]
    if by["read"]:
        out += ["", _TITLES["read"]]
        told = ""
        for f in sorted(by["read"], key=lambda f: not f.why.startswith("LOOK FIRST")):
            more = f.more[1:] if f.more[:1] == [told] else f.more  # one sentence can cite two provisions
            told = f.more[0] if f.more else ""
            out += [f"* {f.place}: {f.what}", *([f"  {f.why}"] if f.why != "in the writer's words" else []), *(f"  {m}" for m in more)]
    if by["exact"]:
        out += ["", _TITLES["exact"], *(line for f in by["exact"] for line in (f"* {f.place}: {f.what}: {f.why}", *(f"  {m}" for m in f.more)))]
    if by["named"]:
        out += ["", "Named without an article: " + "; ".join(f"{f.what} ({f.place})" for f in by["named"])]
    out += ["", f"The passages of the law above are copied from the official texts by program, for the days named: quote them as they stand ([...] marks what is left out; the whole texts are in {folder / 'sources'}). Whether a rule fits the facts, and what the text leaves out, was not checked."]
    return out
