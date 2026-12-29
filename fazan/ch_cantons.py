"""Laws of the Swiss cantons whose collections run on LexWork: `fazan law ch-be search|text|applicable`.

Each collection gives a law as a list of versions with their first and last day, and one version as JSON. A version holds the whole
law, and at its end a table of changes: element, day of the decision, first day. Versions from before the canton changed to LexWork are
PDF only and are not compared. The site corrects some versions "formlos", without an act: only the last text of a day is read.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from functools import cached_property
import json
import re
from typing import Any, Iterable
from urllib.parse import quote

from lxml import html as lxml_html

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note
from fazan.quotes import cut
from fazan.regions import SWITZERLAND, Region
from fazan.starts import apart

TOOL = "law"
CANTONS = {r.code: r for r in SWITZERLAND if r.module == "ch_cantons"}
LANGUAGES = {"de": "German", "fr": "French", "it": "Italian"}  # the Romansh pages of Graubünden write dates and changes in their own way
SECOND = {"ch-be": "fr", "ch-fr": "fr", "ch-vs": "fr", "ch-gr": "it"}  # searched when no German title fits
NOTHING = "[no words on this date]"
MAX_RULES, MAX_NAMED = 12, 6
OLD = "20160101"  # the cantons went over to LexWork before this day, or have only PDFs from before
LIMITS = "federal law, rules of the communes, and rulings can decide the case too, and were not looked for"
_DAY = re.compile(r"(\d\d)\.(\d\d)\.(\d{4})")
_ARTICLE = re.compile(r"(?:§+|Art(?:\.|ikel|icle|icolo|itgel)?)\s*(T?\d[\w'’]*(?:\s*[-–]\s*\d[\w'’]*)?)", re.I)
_WHOLE = re.compile(r"(?:Erlass|Acte|Texte l[ée]gislatif|Atto(?: legislativo| normativo)?)", re.I)
_FINAL = re.compile(r"[üu]bergang|inkraft|in kraft|vollzugsbeginn|transitoire|entr[ée]e en vigueur|transitori|entrata in vigore", re.I)
# "Änderung von Erlassen": what the act changed in other acts, often a list of pages.
_OTHER_ACTS = re.compile(r"(?:[Ää]nderung|Aufhebung|Anpassung|Fremd[äa]nderung|Modification|Abrogation|Modifica|Abrogazione)\b.*(?:Erlass|Recht|Gesetz|actes?|droit|lois?|atti|diritto)", re.I)
_SUPER = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def _days(text: str) -> list[str]:
    return ["".join(d[::-1]) for d in _DAY.findall(text or "")]


def _flat(text: str) -> str:
    return " ".join(text.split())


# ---------------- one version of a law ----------------


@dataclass(frozen=True)
class Version:
    id: int
    begins: str
    ends: str  # its last day, "" when none is given
    corrected: str  # the day the site replaced it by a corrected text of the same first day
    readable: bool
    title: str
    decided: str  # of the act itself, which tells two acts with one number apart
    starts: str


def _version(row: dict[str, Any], act: str) -> Version | None:
    said = str(row.get("version_dates_str") or "")
    when, *told = said.split("(")
    days, own = _days(when), _days(row.get("original_dates_str") or act)
    if not days:
        return None
    # "Version in Kraft von: 01.01.2024 (wurde formlos berichtigt am: 20.03.2024) (Beschlussdatum: 04.12.2023)"
    fixed = _days(told[0]) if len(told) > 1 else []
    return Version(int(row["id"]), days[0], days[1] if len(days) > 1 else "", fixed[0] if fixed else "", bool(row.get("structured_document_id")), str(row.get("title") or ""), own[0] if own else "", own[1] if len(own) > 1 else "")


@dataclass(frozen=True)
class Change:
    """A row of the table at the end of a law."""

    element: str
    kind: str
    source: str
    decided: str
    starts: str


@dataclass
class Unit:
    key: str  # "62ter", "80–82", "ingress", "end-1"
    label: str
    title: str = ""
    lines: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    above: tuple[str, ...] = ()

    @property
    def pid(self) -> str:
        return f"art_{self.key}" if self.key[:1].isdigit() or re.match(r"t\d", self.key) else self.key

    @property
    def empty(self) -> bool:
        """A repealed provision is printed as a number with three dots."""
        return not re.search(r"\w", re.sub(r"(?m)^\S{1,6} (?=…$)", "", "\n".join(self.lines)))


def key_of(number: str) -> str:
    return re.sub(r"\s*–\s*", "–", _flat(number.replace("*", "").replace("’", "'"))).replace(" ", "").lower()


def covers(key: str, wanted: str) -> bool:
    """Whether a number is the one asked for, or a range such as 80–82 around it."""
    span = re.fullmatch(r"(\d+)([a-z']*)–(\d+)([a-z']*)", key)
    if key == wanted or not span:
        return key == wanted
    asked = re.fullmatch(r"(\d+)([a-z']*)", wanted)
    return bool(asked) and (int(span[1]), span[2]) <= (int(asked[1]), asked[2]) and (int(asked[1]) < int(span[3]) or int(asked[1]) == int(span[3]) and asked[2] <= span[4])


def _wanted(article: str) -> str:
    """The key of a provision as people write it: "§ 62ter Abs. 2", "Art. 20", "20 bis"."""
    found = re.match(rf"(?:§+|art(?:\.|ikel|icle|icolo|itgel)?)?\s*(t?\d+(?:-\d+)?(?:\s?{_law.ORDINAL}(?!\w)|[a-z]+'?(?![\w.]))?'?)", article.strip().replace("’", "'"), re.I)
    return key_of(found[1]) if found else article.strip().lower()


class Text:
    """The provisions, the notes and the table of changes of one version."""

    def __init__(self, page: str) -> None:
        self.root = lxml_html.fromstring(f"<div>{page}</div>")
        self.feet = {a.get("id") or a.get("name") or "": _flat(li.xpath("string(.//span[@class='footnote_text'])")) for li in self.root.xpath(".//div[@class='footnotes']//li") for a in li.xpath(".//a[@class='footnote']")}
        self.changes = self._table()
        self.units: list[Unit] = []
        self.annexes: list[str] = []
        for body in self.root.xpath("./div[contains(concat(' ', @class, ' '), ' document ')]"):
            self._walk(body)
        self.units = [u for u in self.units if u.lines or u.key != "ingress"]

    def _table(self) -> list[Change]:
        """The two tables hold the same rows in another order. In both the decision stands before the first day, and the element before the kind."""
        out: list[Change] = []
        for table in self.root.xpath(".//div[@id='modification_table']//table"):
            for row in table.xpath(".//tr[td]"):
                cells = [_flat(c.text_content()) for c in row.xpath("./td")]
                days = [c for c in cells if _DAY.fullmatch(c) or re.fullmatch(r"[?\-–]*", c)]
                words = [c for c in cells if c not in days]
                if len(days) < 2 or not words:
                    continue
                first, second = (_days(d) or [""] for d in days[:2])
                out.append(Change(words[0], words[1] if len(words) > 1 else "changed", words[2] if len(words) > 2 else "", first[0], second[0]))
        return list(dict.fromkeys(out))

    def _words(self, node: Any, notes: list[str]) -> str:
        """The words of an element without the stars and the numbers of footnotes, whose texts go to `notes`."""
        out = [node.text or ""]
        for child in node:
            if isinstance(child.tag, str):
                if child.get("class") == "footnote":
                    if told := self.feet.get((child.get("href") or "").removeprefix("#")):
                        notes.append(told)
                elif child.tag == "img":
                    out.append(" [IMAGE: see the page] ")
                elif not (child.tag == "strong" and _flat(child.text_content()) == "*"):
                    words = self._words(child, notes)
                    out.append(" " + words + " " if child.tag in ("br", "p", "div", "li", "tr") else words.translate(_SUPER) if child.tag == "sup" and words.strip().isdigit() else words)
            out.append(child.tail or "")
        return "".join(out)

    def _said(self, node: Any, notes: list[str]) -> str:
        return _flat(self._words(node, notes))

    def _walk(self, body: Any) -> None:
        above: dict[int, str] = {}
        unit = Unit("ingress", "Ingress")
        self.units.append(unit)
        for e in body:
            kind = e.get("class") or "" if isinstance(e.tag, str) else "comment"
            if kind in ("systematic_number", "title", "abbreviation", "enactment", "comment", "egress_ags_source", "header_text", "annex_title") or not isinstance(e.tag, str):
                continue
            if level := re.search(r"level_(\d+)", kind):
                above = {n: t for n, t in above.items() if n < int(level[1])} | {int(level[1]): self._said(e, unit.notes)}
            elif kind == "article":
                number = _flat("".join(self._words(n, []) for n in e.xpath("./div[@class='article_number']")))
                bare = _flat("".join(self._words(n, []) for n in e.xpath(".//div[@class='article_number']/span[@class='number']"))) or number
                unit = Unit(key_of(bare), number.replace("*", "").strip(), above=tuple(above.values()))
                unit.title = " ".join(self._said(n, unit.notes) for n in e.xpath("./div[@class='article_title']")).strip()
                unit.title = "" if unit.title == "…" else unit.title
                self.units.append(unit)
                for n in e.xpath("./div[@class='article_number']"):
                    self._words(n, unit.notes)
            elif kind == "annex_documents":
                self.annexes += [f"{self._said(a, [])} ({a.get('href')})" for a in e.xpath(".//a[@href]")]
            elif kind.startswith("egress"):
                unit = self._end(e, unit)
            else:
                unit.lines += self._lines(e, unit.notes)

    def _end(self, node: Any, unit: Unit) -> Unit:
        """What stands behind the last article. Some cantons print the transitional rules of later acts there, each under a line in bold type."""
        for part in node.xpath("./p|./ul/li|./ol/li|./table//tr") or [node]:
            notes: list[str] = []
            words = self._said(part, notes)
            bold = part.xpath("./strong|./b|./em/strong")
            if words and (not unit.key.startswith("end-") or bold and _flat(bold[0].text_content()) != "*"):
                unit = Unit(f"end-{sum(u.key.startswith('end-') for u in self.units) + 1}", f"End of the act, part {sum(u.key.startswith('end-') for u in self.units) + 1}")
                self.units.append(unit)
            unit.lines += [words] if words else []
            unit.notes += notes
        return unit

    def _lines(self, e: Any, notes: list[str]) -> list[str]:
        if e.tag == "table":
            cells = [[self._said(c, notes) for c in row.xpath("./td|./th")] for row in e.xpath(".//tr")]
            join = " " if "enumeration_item" in (e.get("class") or "") else " | "
            return [line for row in cells if (line := join.join(c for c in row if c or join != " ")).strip(" |")]
        parts = [p for p in e if isinstance(p.tag, str) and p.tag in ("p", "table", "ul", "ol", "div")]
        if not parts:
            return [words] if (words := self._said(e, notes)) else []
        number = " ".join(self._said(n, notes) for n in e.xpath("./span"))
        out = [line for p in parts for line in (self._lines(p, notes) if p.tag in ("table", "ul", "ol", "div") else [self._said(p, notes)]) if line]
        return [f"{number} {out[0]}".strip(), *out[1:]] if out else [number] if number else []

    def about(self, wanted: str) -> list[Change]:
        """The changes of a provision, and those of the act as a whole apart from its first text."""
        out = []
        for c in self.changes:
            named = _ARTICLE.match(c.element)
            if named and covers(key_of(re.sub(r"(?<=\d)-(?=\d)", "–", named[1]) if not named[1].upper().startswith("T") else named[1]), wanted) or _WHOLE.fullmatch(c.element) and not re.search(r"erstfassung|grunderlass|premi[èe]re|prima", c.kind, re.I):
                out.append(c)
        return out


# ---------------- a law with its versions ----------------


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force, not_published or unknown
    printed: str
    plain: str = ""
    version: Version | None = None
    units: tuple[Unit, ...] = ()
    changes: tuple[Change, ...] = ()
    unread: str = ""  # why the words of the day are not known
    open: tuple[str, ...] = ()  # for the reader to judge
    text: "Text | None" = None


class Law:
    def __init__(self, canton: Region, number: str, lang: str) -> None:
        self.canton, self.number, self.lang = canton, number, lang
        self.id = f"{canton.code}/{number}"
        self.site = f"https://{HOSTS[canton.code]}"
        # The laws of the communes of Basel-Stadt have a space in their number: "RiE 440.100".
        self.path = quote(number.replace("-", " ", 1) if canton.code == "ch-bs" else number, safe="")
        self.read: dict[int, tuple[Text, str, str, bytes]] = {}
        self.data = self._get()
        spoken = [str(x["language"]["iso639_1_code"]) for x in self.data["selected_version"].get("available_languages") or []]
        self.spoken = [x for x in spoken if x in LANGUAGES]
        if lang not in spoken:
            die(f"{self.id} has no {LANGUAGES[lang]} text, only {', '.join(LANGUAGES.get(x, x) for x in spoken) or 'one without a language'}", EXIT_NOT_FOUND, tool=TOOL)
        rows = [self.data["selected_version"], *(self.data.get("old_versions") or []), *(self.data.get("future_versions") or [])]
        held = {int(r["id"]): _version(r, str(self.data.get("text_of_law_dates_str") or "")) for r in rows}
        if None in held.values() or not held:
            die(f"{self.site} gives a version of {self.id} without its first day: nothing can be said about dates. Look at {self.page()}", EXIT_UPSTREAM, tool=TOOL)
        self.versions = sorted((v for v in held.values() if v), key=lambda v: (v.begins, not v.corrected, v.id))
        self.newest = int(self.data["selected_version"]["id"])

    @property
    def title(self) -> str:
        return _flat(str(self.data.get("title") or self.id))

    def page(self, version: Version | None = None) -> str:
        return f"{self.site}/app/{self.lang}/texts_of_law/{self.path}" + (f"/versions/{version.id}" if version else "")

    def pdf(self, version: Version) -> str:
        return f"{self.site}/api/{self.lang}/versions/{version.id}/pdf_file"

    def _get(self, version: int = 0) -> dict[str, Any]:
        url = f"{self.site}/api/{self.lang}/texts_of_law/{self.path}" + (f"/versions/{version}" if version else "")
        status, body, headers, final = cached_get(url, headers={"Accept": "application/json"}, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
        if status == 404 and not version:
            die(f"the collection of {self.canton.name} has no law with the number {self.number}. Find it with `fazan search --in {self.canton.code} WORDS`", EXIT_NOT_FOUND, tool=TOOL)
        data = _json(status, body, url)
        law = data.get("text_of_law") if isinstance(data, dict) else None
        chosen = law.get("selected_version") if isinstance(law, dict) else None
        if not isinstance(chosen, dict) or "id" not in chosen or version and int(chosen["id"]) != version:
            die(f"{url} did not give the version asked for; try again later", EXIT_UPSTREAM, tool=TOOL)
        if chosen.get("xhtml_tol"):
            self.read[int(chosen["id"])] = (Text(chosen["xhtml_tol"]), final, headers[RETRIEVED_AT], body)
        return law

    def text(self, version: Version) -> tuple[Text, str, str, bytes]:
        if version.id not in self.read:
            self._get(version.id)
        if version.id not in self.read or not any(u.lines for u in self.read[version.id][0].units):
            die(f"{self.site} gave no text for {self.id}, version from {_law._iso_date(version.begins)}; open {self.pdf(version)}", EXIT_UPSTREAM, tool=TOOL)
        return self.read[version.id]

    @cached_property
    def latest(self) -> list[Change]:
        return self.read[self.newest][0].changes if self.newest in self.read else []

    def on(self, day: str) -> tuple[Version | None, str, str]:
        """(the version of a day, the state of the act without one, why there is none). State unknown: the source does not tell."""
        fit = [v for v in self.versions if v.begins <= day and not v.corrected and (not v.ends or day <= v.ends)]
        if len(fit) == 1:
            return fit[0], "in_force", ""
        about = f"{self.id}, {_law._iso_date(day)}"
        if fit:
            return None, "unknown", f"{about}: the collection has two versions for this day: {', '.join(self.page(v) for v in fit)}"
        first, last = self.versions[0], max(self.versions, key=lambda v: v.begins)
        if day < first.begins:
            if first.decided and day < first.decided:
                return None, "not_published", f"the act was decided on {_law._iso_date(first.decided)}"
            # Some collections give the day of a reprint as the start of an old act: 1974 and 2009. Such a day proves nothing.
            if first.starts and day < first.starts and int(first.starts) - int(first.decided) < applicable.RECENT:
                return None, "not_yet_in_force", f"the act starts on {_law._iso_date(first.starts)}"
            return None, "unknown", f"{about}: the first text in the collection is of {_law._iso_date(first.begins)}, and the act is older. Look for an older text in the printed collection of the canton"
        if self.data.get("abrogated") and last.ends and day > last.ends:
            return None, "not_in_force", _flat(str(self.data.get("abrogated_dates_str") or f"repealed after {_law._iso_date(last.ends)}"))
        return None, "unknown", f"{about}: no version of the collection holds this day. See the list at {self.page()}"

    def _changed_later(self, version: Version, text: Text, wanted: str, day: str) -> str:
        """Why the words of this version are not those of the day, "" when nothing says so."""
        mine = text.about(wanted)
        if late := [c for c in mine if c.starts > day]:
            return f"the text for {_law._iso_date(day)} holds a change that started later: {_named(late)}. The words of that day are not here"
        if version.id == self.newest or version.decided != next(v.decided for v in self.versions if v.id == self.newest):
            return ""
        known = {(c.decided, c.starts) for c in mine}
        lacking = [c for c in self.read[self.newest][0].about(wanted) if c.starts and c.starts <= day and max(c.decided, c.starts) > version.begins and (c.decided, c.starts) not in known] if self.newest in self.read else []
        return f"the text for {_law._iso_date(day)} lacks a change that a later version dates before that day: {_named(lacking)}. Read that act" if lacking else ""

    def _base(self, version: Version, u: Unit, day: str) -> list[str]:
        """The first text of an act from before the collection went over to LexWork can hold later changes: Bern dates one 2001 to 2015."""
        if version is not self.versions[0] or version.begins != version.starts or version.begins >= OLD or not version.ends:
            return []
        dated = sorted(d for d in _law.dates_in(" ".join(u.notes)) if day < d <= version.ends)
        return [f"the oldest text of the collection is dated from the start of the act, {_law._iso_date(version.begins)}, to {_law._iso_date(version.ends)}. Such a text can hold changes from that time without a day: " + (f"a note to {u.label} names {_law._iso_date(dated[0])}. " if dated else "") + "look in the printed collection for changes before you rely on it"]

    def _judged(self, version: Version, text: Text, u: Unit, day: str) -> tuple[str, str, str, tuple[str, ...]]:
        """(state, printed, why the words are not known, open points) of one provision of a version."""
        wanted = u.key.partition("–")[0]
        mine = [c for c in text.about(wanted)] if u.pid.startswith("art_") else []
        source = note(HOSTS[self.canton.code].removeprefix("www."))
        name = f"{u.pid} — {u.label}{f': {u.title}' if u.title else ''}"
        if u.pid.startswith("art_") and (why := self._changed_later(version, text, wanted, day)):
            return "unknown", heading(name, ["CHECK: the collection does not prove the words of this date"]) + "\n[not known]", f"{self.id}, {u.label}: {why}", ()
        later, since = apart((x for x in text.units if x is not u), wanted, day) if u.pid.startswith("art_") else ("", "")
        if later:
            return "unknown", heading(name, ["CHECK: the collection does not prove the words of this date"]) + "\n[not known]", f"{self.id}, {u.label}: the act started in steps, and this provision, or a part of it, may not have started on {_law._iso_date(day)}: {cut(later, 300)}", ()
        back = [c for c in mine if c.starts and c.starts <= day < c.decided]
        told = [f"{u.label}: a change was decided after {_law._iso_date(day)} with effect from before it: {_named(back)}. On that day itself other words stood in the law"] if back else []
        told += [f"{u.label}: the collection gives no first day for this change: {_named(c for c in mine if not c.starts)}"] if any(not c.starts for c in mine) else []
        told += self._base(version, u, day)
        notes = [f"{source}{n}" for n in (*dict.fromkeys(u.notes), *_acts(mine)[-MAX_RULES:])]
        gone = u.empty and u.pid.startswith("art_")
        ended = max((c.starts for c in mine if re.search(r"aufgehoben|abrog", c.kind, re.I)), default="")
        mark = f"NOT IN FORCE on this date: repealed{f' from {ended}' if ended else ''}" if gone else f"text of the act since {max(version.begins, since)}"
        lines = [NOTHING] if gone else u.lines or ["[only a heading]"]
        return "not_in_force" if gone else "in_force", "\n".join([heading(name, [mark]), *lines, *(["", *notes] if notes else [])]), "", tuple(told)

    def wording(self, article: str, day: str) -> Wording:
        wanted = _wanted(article)
        name = f"art_{wanted} — {article}" if re.match(r"t?\d", wanted) else f"{re.sub(r'\W+', '-', wanted)} — {article}"
        version, state, why = self.on(day)
        if version is None and state == "unknown":
            return Wording(state, heading(name, ["CHECK: the collection does not prove the words of this date"]) + "\n[not known]", unread=why)
        if version is None:
            mark = {"not_in_force": "NOT IN FORCE", "not_published": "NOT IN FORCE", "not_yet_in_force": "NOT YET IN FORCE"}[state]
            return Wording(state, heading(name, [f"{mark} on this date: {re.sub('[;\\[\\]]', ',', why)}"]) + f"\n{NOTHING}", state)
        if not version.readable:
            span = f"{_law._iso_date(version.begins)}{f' to {_law._iso_date(version.ends)}' if version.ends else ''}"
            return Wording("unknown", heading(name, ["CHECK: the text of this date is a PDF, which is not read here"]) + "\n[not known]", version=version, unread=f"the text for {_law._iso_date(day)} (version of {span}) is only a PDF: {self.pdf(version)}. Open it and compare it by eye")
        text = self.text(version)[0]
        units = [u for u in text.units if covers(u.key, wanted)]
        if not units:
            state = "not_in_force"
            return Wording(state, heading(name, ["NOT IN FORCE on this date: the text of the act has no such provision"]) + f"\n{NOTHING}", state, version, text=text)
        read = [self._judged(version, text, u, day) for u in units]
        states = [r[0] for r in read]
        state = "unknown" if "unknown" in states else "in_force" if "in_force" in states else states[0]
        told = [t for r in read for t in r[3]]
        if len(units) > 1:
            told.append(f"on {_law._iso_date(day)} the act has {len(units)} provisions with the number {units[0].label}: say which one is about your case")
        plain = "\n".join(line for s, u in zip(states, units) for line in (s, *([] if u.empty else u.lines)))
        return Wording(state, "\n\n".join(r[1] for r in read), plain, version, tuple(units), tuple(c for u in units for c in text.about(u.key.partition("–")[0])), next((r[2] for r in read if r[2]), ""), tuple(told), text)

    def where(self, changes: Iterable[Change]) -> str:
        """How a person finds the acts behind some changes: the PDFs that the collection names, or its chronological part."""
        sources = {c.source for c in changes}
        files = [str(d["pdf_link"]) for d in self.data.get("change_documents") or [] if isinstance(d, dict) and d.get("number") in sources and d.get("pdf_link")]
        return f"Open {', '.join(files[:MAX_NAMED])}" if files else f"Find them by the day of the decision in the chronological collection at {self.site}/app/{self.lang}/"

    def corrected(self, version: Version) -> str:
        """What to know about a version that the site replaced without an act."""
        days = [v.corrected for v in self.versions if v.corrected and v.begins == version.begins]
        return f"the editors corrected the text from {_law._iso_date(version.begins)} without an act (\"formlos berichtigt\"), last on {_law._iso_date(max(days))}. The corrected words are the ones here" if days else ""


def _acts(changes: Iterable[Change]) -> list[str]:
    """The changes by the act that made them, the oldest first. One act can change 60 lines of a tariff."""
    acts: dict[tuple[str, str, str], dict[str, None]] = {}
    for c in sorted(changes, key=lambda c: (c.starts, c.decided)):
        acts.setdefault((c.decided, c.starts, c.source), {})[re.sub(r", (?:Tabelle|tableau|tabella)\b.*", ", table", c.element, flags=re.I) + f" {c.kind}"] = None
    day = lambda d: _law._iso_date(d) if d else "a day not given"  # noqa: E731
    return [f"decided {day(made)}, in force from {day(starts)}{f' ({source})' if source else ''}: {', '.join(told)}" for (made, starts, source), told in acts.items()]


def _named(changes: Iterable[Change]) -> str:
    listed = _acts(changes)[::-1]
    return "; ".join(listed[:MAX_NAMED]) + (f"; and {len(listed) - MAX_NAMED} more" if len(listed) > MAX_NAMED else "")


def open_law(canton: Region, number: str, lang: str) -> Law:
    if canton.code != "ch-zh":
        return Law(canton, number, lang)
    from fazan import ch_zh  # it builds on this module
    return ch_zh.Law(canton, number, lang)


HOSTS = {code: re.search(r"https://([\w.-]+)", r.credit)[1] for code, r in CANTONS.items()}


def _json(status: int, body: bytes, url: str) -> Any:
    try:
        if status == 200:
            return json.loads(body)
    except ValueError:
        pass
    die(f"{url} gave no data (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)


# ---------------- commands ----------------


def _number(canton: str, systematic: str) -> str:
    """How a number is written here: Glarus cites VI C/1/1 and its addresses have VI-C.1.1; Basel-Stadt has "RiE 440.100"."""
    return systematic.replace(" ", "-").replace("/", ".") if canton in ("ch-gl", "ch-bs") else systematic


def find_laws(canton: str, query: str, lang: str = "de") -> list[dict[str, str]]:
    """Laws with these words in their title, those in force first."""
    if canton == "ch-zh":
        from fazan import ch_zh
        return ch_zh.find_laws(query, lang)
    url = f"https://{HOSTS[canton]}/api/{lang}/texts_of_law/lightweight_index"
    status, body, _, _ = cached_get(url, params={"show_abrogated": "true"}, headers={"Accept": "application/json"}, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    data = _json(status, body, url)
    if not isinstance(data, dict) or not all(isinstance(rows, list) for rows in data.values()):
        die(f"{url} did not give its list of laws; try again later", EXIT_UPSTREAM, tool=TOOL)
    words = query.lower().split()
    out = []
    for r in (r for rows in data.values() for r in rows):
        title, over = _flat(str(r.get("title") or "")), bool(r.get("abrogated"))
        if all(w in title.lower() for w in words):
            row = {"id": f"{canton}/{_number(canton, str(r['systematic_number']))}", "title": title, "citation_url": f"https://{HOSTS[canton]}/app/{lang}/texts_of_law/{quote(_number(canton, str(r['systematic_number'])) if canton == 'ch-gl' else str(r['systematic_number']), safe='')}"}
            exact = re.search(rf"(?<!\w){re.escape(query.lower())}(?!\w)", title.lower())
            out.append(((over, not exact, bool(re.match(r"(?:Voll\w+)?(?:verordnung|reglement|beschluss|ordonnance|règlement|arrêté)", title, re.I)), len(title)), {**row, **({"vigencia_agotada": "S"} if over else {})}))
    return [row for _, row in sorted(out, key=lambda o: o[0])]


def cmd_search(a: argparse.Namespace) -> None:
    if a.source not in CANTONS:
        _law.which("canton", SWITZERLAND)
    canton, query = CANTONS[a.source], _flat(a.query)
    if not re.search(r"\w", query):
        die("write one or more words of the title", EXIT_USAGE, tool=TOOL)
    rows = find_laws(canton.code, query, a.lang or "de")
    if not rows and not a.lang and canton.code in SECOND:
        rows = find_laws(canton.code, query, SECOND[canton.code])
    if not rows:
        die(f"No law of {canton.name} has {query!r} in its title. The titles are {canton.language}", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def _request(a: argparse.Namespace) -> tuple[Law, str]:
    found = recognise(a.id)
    if found is None or found.source not in CANTONS:
        c = CANTONS.get(a.source) or next(iter(CANTONS.values()))
        die(f"{a.id!r} is not a law of a Swiss canton that is read here: write the code of the canton and the number in its collection, such as {c.example}. Find it with `fazan search --in {c.code} WORDS`", EXIT_USAGE, tool=TOOL)
    if a.source in CANTONS and found.source != a.source:
        die(f"{a.id} is a law of {CANTONS[found.source].name}: ask `fazan law {found.source}`", EXIT_USAGE, tool=TOOL)
    spoken = re.search(r"://[^/]+/(?:app|api)/(de|fr|it)/|/data/[^/]+/(de|fr|it)\b", a.id)
    if found.source == "ch-zh" and a.article:  # it writes "§ 17 a" for what others print as § 17a, and has annexes in the same file
        a.article = re.sub(r"^(\W*(?:art\w*\.?\s*)?\d+) ([a-z])(?![\w.])", r"\1\2", re.sub(r"^(anh[aä]nge?)\s+(\w+)$", r"\1-\2", a.article.strip(), flags=re.I), flags=re.I)
    lang = a.lang or (spoken[1] or spoken[2] if spoken else "de")
    return open_law(CANTONS[found.source], found.id.partition("/")[2], lang), a.article or ""


def _past(law: Law, day: str) -> None:
    if day > _law._today8():
        coming = next((v.begins for v in law.versions if v.begins > _law._today8()), "")
        die(f"{_law._iso_date(day)} is still to come: nobody can say yet what the law will be" + (f". The collection announces a text from {_law._iso_date(coming)}: {law.page()}" if coming else ""), EXIT_USAGE, tool=TOOL)


def _missing(law: Law, article: str, read: Iterable[Wording]) -> None:
    """Ends the run when no version that was read has the provision."""
    texts = [w for w in read if w.text]
    if not texts or any(w.units for w in texts):
        return
    annexes = list(dict.fromkeys(x for w in texts for x in w.text.annexes))
    if re.match(r"(?:anhang|annex|allegat|anh\.)", article.strip(), re.I) and annexes:
        die(f"the annexes of {law.id} are PDFs, which are not read here. Open them: {'; '.join(annexes[:MAX_NAMED])}", EXIT_UPSTREAM, tool=TOOL)
    die(f"{law.id} has no provision {article!r} in the versions of {', '.join(sorted({_law._iso_date(w.version.begins) for w in texts if w.version}))}. Look at {law.page()}", EXIT_NOT_FOUND, tool=TOOL)


def cmd_text(a: argparse.Namespace) -> None:
    law, article = _request(a)
    day = _law._check_date8(a.as_of, "--as-of") or _law._today8()
    _past(law, day)
    version, state, why = law.on(day)
    if version is None:
        die(f"{law.id}: {why}" if state == "unknown" else f"{law.id} was not in force on {_law._iso_date(day)}: {why}", EXIT_UPSTREAM if state == "unknown" else EXIT_NOT_FOUND, tool=TOOL)
    label = ""
    gaps = [LIMITS]
    if article:
        w = law.wording(article, day)
        if w.unread:
            die(f"{law.id}: {w.unread}", EXIT_UPSTREAM, tool=TOOL)
        if not w.units:
            _missing(law, article, [w, *([law.wording(article, _law._today8())] if day != _law._today8() else [])])
        printed, state, label = w.printed, w.state, w.units[0].label if w.units else article
        gaps += w.open
    else:
        if not version.readable:
            die(f"{law.id}: the version from {_law._iso_date(version.begins)} is only a PDF, which is not read here: {law.pdf(version)}", EXIT_UPSTREAM, tool=TOOL)
        text = law.text(version)[0]
        read = [law._judged(version, text, u, day) for u in text.units]
        printed = "\n\n".join(r[1] for r in read)
        if unread := sum(bool(r[2]) for r in read):
            gaps.append(f"{unread} of the {len(read)} provisions have no words here, because the collection does not prove them for that day. Ask for one with --article to see why")
        told = [t for r in read for t in r[3]]
        told = list(dict.fromkeys(told))
        gaps += told if len(told) < 3 else [f"{len(told)} provisions have an open point on their dates. Ask for one with --article to see it"]
        gaps += [f"the annexes are PDFs and are not in this text: {'; '.join(text.annexes[:MAX_NAMED])}"] if text.annexes else []
    gaps += [told for told in (law.corrected(version),) if told]
    for told in (*gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {law.id}: {told}", tool=TOOL)
    _, url, retrieved, body = law.text(version)
    page = law.page(version)
    title = _flat(version.title) or law.title
    head = [f"# {title}{f', {label}' if label else ''}", "", f"- **Act:** `{law.id}` ({law.canton.name})", f"- **Citation URL:** {page}", f"- **Text of:** {_law._iso_date(day)}, version from {_law._iso_date(version.begins)}, {LANGUAGES[law.lang]}", f"- **Source:** {law.canton.credit}", *(f"- **WARNING:** {g}" for g in gaps)]
    write_artifact(
        a.out,
        safe_filename(f"{law.id}{f'_{label}' if label else ''}{f'_{law.lang}' if law.lang != 'de' else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", printed]) + "\n",
        kind="law",
        source_url=url,
        retrieved_at=retrieved,
        source_bytes=body,
        citation_url=page,
        version_or_as_of=day,
        extra={"id": law.id, "jurisdiction": law.canton.code, "official": True, "article": label or None, "text_language": law.lang, "act_status": state, "gaps": gaps, "unmerged_changes": []},
    )


def _rules(text: Text, wanted: str, near: list[Change], young: bool, shown: set[str]) -> list[Unit]:
    """The rules of the act on its own start and on older cases: those that name the provision or an act that changed it, or all when the act is young."""
    days = {c.decided for c in near if c.decided}
    out = []
    for u in text.units:
        around = " ".join((*u.above, u.title, *(u.lines[:1] if u.key.startswith("end-") else [])))
        if u.key in shown or u.empty or not _FINAL.search(around) or _OTHER_ACTS.match(u.title):
            continue
        said = " ".join((around, *u.lines))
        # "gelten die Artikel 38, 40 und 42 in der folgenden Fassung", but not "Art. 317 ... Fr. 40 128".
        names = re.search(rf"(?:\bart(?:\.|t\.|ikeln?|icles?|icol[oi])|§)[^;:]{{0,60}}?(?<![\w.]){re.escape(wanted)}(?![\w']|\.\d|\s\d{{3}})", said, re.I)
        if young or names or days & {*_days(said), *_law.dates_in(said)}:
            out.append(u)
    return out


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    law, article = _request(a)
    if not article:
        die(f"which provision? For example `fazan compare {law.canton.example} {law.canton.article}`", EXIT_USAGE, tool=TOOL)
    _past(law, max(days.values()))
    names = {day: [n for n, d in days.items() if d == day] for day in sorted(set(days.values()))}
    found = {day: law.wording(article, day) for day in names}
    _missing(law, article, found.values())
    first, last = min(names), max(names)
    gaps: dict[str, bool] = {LIMITS: False}
    notes: list[str] = []
    body: list[str] = []
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
        gaps |= {w.unread: True} if w.unread else {}
        gaps |= dict.fromkeys(w.open, False)
        if w.version and (told := law.corrected(w.version)) and told not in notes:
            notes.append(told)
        if w.state in ("not_published", "not_yet_in_force"):
            gaps[f"on {_law._iso_date(day)} this act was not in force, and an older act can have governed then. Look for it: this number does not lead to it"] = False
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", words, ""]
    acts = {w.version.decided: (day, w.version) for day, w in found.items() if w.version}
    if len(acts) > 1:
        gaps[f"on the dates of this case the number {law.number} was that of different acts: {'; '.join(f'{_flat(v.title)}, decided {_law._iso_date(d)}, on {_law._iso_date(day)}' for d, (day, v) in acts.items() if d)}. The same article number can be about something else: compare the subjects"] = False
    wanted = _wanted(article)
    recent = str(int(first) - applicable.RECENT)
    changes = list(dict.fromkeys(c for w in found.values() for c in w.changes))
    near = [c for c in changes if c.starts and recent < c.starts <= last]
    texts = [w for w in reversed(found.values()) if w.text]
    shown = {u.key for w in texts for u in w.units}
    rules: dict[str, Unit] = {}
    for w in {w.version.id: w for w in texts if w.version}.values():
        for u in _rules(w.text, wanted, near, bool(w.version.starts) and w.version.starts > recent, shown):
            rules.setdefault(u.key + "\n".join(u.lines), u)
    printed = list(rules.values())
    if len(printed) > MAX_RULES:
        gaps[f"the act has more rules on its start and on older cases than are printed here: {', '.join(u.label for u in printed[MAX_RULES:])}"] = False
    if near:
        gaps[f"what the acts behind these changes say about older cases was not read here: {_named(near)}. {law.where(near)} and look for a rule on their start"] = False
    if later := next((v.begins for v in law.versions if v.begins > days["today"]), ""):
        notes.append(f"the collection announces a text of the act from {_law._iso_date(later)}: it is not shown here")
    if len(law.spoken) > 1:
        others = [LANGUAGES[x] for x in law.spoken if x != law.lang]
        notes.append(f"{LANGUAGES[law.lang]} text. The act also exists in {' and '.join(others)}, and the words of the languages can differ: `fazan law {law.canton.code} text {law.id} --article {article} --lang {next(x for x in law.spoken if x != law.lang)}`")
    known = {day: w for day, w in found.items() if not w.unread}
    label = next((u.label for w in reversed(found.values()) for u in w.units), article)
    said = " ".join(line for u in printed for line in u.lines)
    newest = next((w for w in texts if w.version), None)
    url = law.text(newest.version)[1] if newest and newest.version else law.page()
    source = note(HOSTS[law.canton.code].removeprefix("www."))
    ruled = [line for u in printed[:MAX_RULES] for line in (heading(f"{u.pid} — {u.label}{f': {u.title}' if u.title else ''}", []), *u.lines, *(f"{source}{n}" for n in u.notes), "")]
    return applicable.Comparison(
        act=law.id,
        article=label,
        title=f"{law.title} ({law.canton.name}), {label}",
        body=[*body, RULES, "", *([f"## {law.id}: {law.title}", "", *ruled] if printed else [])],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({w.plain for w in known.values()}) > 1 or bool(near) and any(first < d for d in applicable.rule_dates(said)),
        changing_acts=[{"id": law.id, "rules": len(printed[:MAX_RULES])}] if printed else [],
        gaps=gaps,
        source_url=url,
        citation_url=law.page(newest.version if newest else None),
        notes=notes,
        recent=[law.id] if printed and near else [],
        own={"text_language": law.lang, "official": True},
    )


def add_parser(top: Any) -> None:
    listed = ", ".join(r.name for r in CANTONS.values())
    p = top.add_parser("ch-cantons", aliases=list(CANTONS), help=f"Laws of Swiss cantons: {listed}. Use the code of the canton in place of ch-cantons. No federal law, no rules of communes, no rulings")
    sub = p.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by the words of its title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--lang", choices=list(LANGUAGES), help="default: German, then the second language of the canton")
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole law, as it stood on a day")
    p.add_argument("id", help="ch-be/661.11 (the code of the canton and the number in its collection), or the address of the law")
    p.add_argument("--article", help='20, "§ 62ter", T1-1')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--lang", choices=list(LANGUAGES), help="default: the one of the address, or German")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the transitional provisions of the act", comparison)
    p.add_argument("id")
    p.add_argument("--article")
    p.add_argument("--lang", choices=list(LANGUAGES), help="`fazan compare` uses German")
