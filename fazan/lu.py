"""Luxembourg law from Legilux: `fazan law lu search|text|applicable`.

Legilux keeps dated consolidated texts of about 1,400 acts, the main codes among them. Every other act has its first wording
only, which is never taken for the words of a later day. What an act changed, and from when, is told by the register of the
acts that modify it: it names the act and not its articles.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import dataclass, field, replace
from functools import cached_property
import re
from typing import Any, Iterable

from lxml import etree

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.jolux import LANGUAGE, Note, Site, Text, Unit, Version, day8, part_title, plain_title, quoted, words
from fazan.passages import RULES, SECTION, heading, note

TOOL = "law"
DATA, WEB = "http://data.legilux.public.lu/", "https://legilux.public.lu/"
LEG = DATA + "eli/etat/leg/"
NOTE = note("Legilux")
MAX_RULES = 8  # changing acts read for the rules of one comparison
FOUND = 400  # acts asked for in one search

_DAY = rf"\d{{1,2}}\s*(?:er)?\s+(?:{'|'.join(_law.MONTHS)})\s+\d{{4}}"
_MENTION = re.compile(rf"(?:L|Lois?|R|Règl(?:ement)?|A|Arr(?:êté)?)\b\.?[^()]{{0,30}}?{_DAY}")  # "( L. 23 juillet 2024 )": who wrote the words below
_REPEALED = re.compile(r"[\W_]*(?:implicitement\s+)?(?:abrogé|supprimé)e?s?\b(?:\s*(?:par|implicitement|\(|L\.)[^;]{0,120})?\W*", re.I)
_LACKS = re.compile(r"NE CONTIENT PAS ENCORE[^.\\]*", re.I)
_FINAL = re.compile(r"transitoire|entrée en vigueur|mise en vigueur|\bfinales?\b", re.I)
_APPLIES = re.compile(
    r"entr(?:e|ent|era|eront|ée|ées)\s+en\s+(?:vigueur|application)|(?:produi|sor)(?:t|sent|tent)\s+(?:ses|leurs)\s+effets|dispositions?\s+transitoires?"
    r"|(?:présente|loi|règlement|articles?)\b[^.;]{0,80}\b(?:prend|prennent)\s+effet"
    r"|(?:reste|demeure)(?:nt)?\s+(?:soumis|régi|applicable)|(?:s['’]applique(?:nt|ra|ront)?|applicables?)\b[^.;]{0,60}\b(?:à partir d|à compter d|en cours|conclus|introduit|pendant)", re.I
)


def _site() -> Site:
    # The server answers a GET only: a POST gets 405 or 406.
    return Site("Legilux", "https://data.legilux.public.lu/sparqlendpoint", DATA, WEB, lambda url, **how: cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL, **how))


def _xml(files: dict[str, str]) -> str:
    return files.get("xml") or files.get("xml-akomantoso") or ""


def _pdf(files: dict[str, str]) -> str:
    return files.get("pdf") or files.get("pdfa") or files.get("html") or ""


# ---------------- a file of Legilux as the reader of jolux.py expects it ----------------

_DROPPED = {"indexterms", "index", "eop", "mod", "del"}  # key words, page ends, and words that are struck out: no law
_HOLDERS = {"article", "paragraph", "li", "td", "th", "content", "alinea", "embeddedStructure", "mainBody"}  # text can stand in them without a <p>
_BLOCK = {"p", "ol", "ul", "li", "table", "alinea", "content", "paragraph", "article", "embeddedStructure", "chapter", "section", "heading", "num"}


def _name(e: Any) -> str:
    return etree.QName(e).localname if isinstance(e.tag, str) else ""


def _tag(like: Any, name: str) -> str:
    return f"{{{etree.QName(like.tag).namespace}}}{name}"


def _make(like: Any, name: str, text: str = "") -> Any:
    out = etree.Element(_tag(like, name))
    out.text = text or None
    return out


def _drop(e: Any) -> None:
    """Takes an element out and leaves what follows it: empty elements stand in the middle of words of the law."""
    before, parent = e.getprevious(), e.getparent()
    if before is not None:
        before.tail = (before.tail or "") + (e.tail or "")
    else:
        parent.text = (parent.text or "") + (e.tail or "")
    parent.remove(e)


def _scl(e: Any, name: str) -> str:
    return next((v for k, v in e.attrib.items() if etree.QName(k).localname == name), "")


def _roman(n: int) -> str:
    out = ""
    for value, sign in ((50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        out, n = out + sign * (n // value), n % value
    return out


def _counted(symbol: str, n: int) -> str:
    """The sign of the n-th point of a list, which the file gives by the sign of the first one: 1°, a), (1), i."""
    letters = "abcdefghijklmnopqrstuvwxyz"
    signs = {"1": str(n), "a": letters[(n - 1) % 26] * ((n - 1) // 26 + 1), "i": _roman(n)}
    signs |= {"A": signs["a"].upper(), "I": signs["i"].upper()}
    if fixed := {"dash": "–", "dot": "•"}.get(symbol):
        return fixed
    form = re.fullmatch(r"(\W*)([1aiAI])(\W*)", symbol)
    return form[1] + signs[form[2]] + form[3] if form else ""


def _wrap(e: Any) -> None:
    """Puts loose words of an element into paragraphs, between the blocks it holds."""
    run: list[Any] = []

    def close(before: Any) -> None:
        nonlocal run
        if run and any(" ".join("".join(r.itertext()).split()) or len(r) for r in run):
            p = _make(e, "p")
            for r in run:
                p.append(r)
            before.addprevious(p) if before is not None else e.append(p)
        run = []

    if (e.text or "").strip():
        run.append(_make(e, "span", e.text))
    e.text = None
    for child in list(e):
        tail, child.tail = child.tail, None
        if _name(child) in _BLOCK or any(_name(d) in _BLOCK for d in child.iterdescendants()):
            close(child)
        else:
            e.remove(child)
            run.append(child)
        if (tail or "").strip():
            run.append(_make(e, "span", tail))
    close(None)


def _notes(root: Any) -> None:
    """Puts each note where its number stands."""
    held = {n.get("id"): n for n in root.iter("{*}note")}
    for ref in list(root.iter("{*}noteRef")):
        if (found := held.get(ref.get("href", "").removeprefix("#"))) is not None:
            told = _make(ref, "authorialNote")
            told.extend(deepcopy(child) for child in found)
            told.tail = ref.tail
            ref.getparent().replace(ref, told)


def _mentions(root: Any) -> None:
    """Makes a note of "( L. 23 juillet 2024 )", by which the editors say who wrote the words that follow."""
    for ref in list(root.iter("{*}ref")):
        parent, before = ref.getparent(), ref.getprevious()
        if any(_name(a) in ("authorialNote", "note", "meta", "embeddedStructure") for a in ref.iterancestors()):
            continue
        said = (before.tail if before is not None else parent.text) or ""
        after = (ref.tail or "").lstrip()
        if not said.rstrip().endswith("(") or not after.startswith(")") or not _MENTION.fullmatch(" ".join("".join(ref.itertext()).split())):
            continue
        said = said.rstrip()[:-1]
        if before is not None:
            before.tail = said
        else:
            parent.text = said
        told = _make(ref, "authorialNote")
        parent.replace(ref, told)
        ref.tail = None
        told.append(ref)
        told.tail = after[1:] if said.strip() or not after.startswith(").") else after[2:]


def prepared(root: Any) -> Any:
    """The tree of a file with the words of the law only, the notes in their places and the numbers of its lists written out."""
    for a in root.iter("{*}article"):
        if since := next((" ".join((j.text or "").split()) for j in a.iter("{*}jolux") if _scl(j, "name") == "dateApplicability"), ""):
            a.set("since", since)
        number = a.find("{*}num")
        if a.get("style") == "del" or number is not None and number.find(".//{*}del") is not None and not re.search(r"\w", _kept(number)):
            a.set("struck", "1")
            if number is not None:
                for d in number.iter("{*}del"):
                    d.tag = _tag(d, "span")
        a.set("id", re.sub(r"(?<=\w)_\d{8}$", "", a.get("id", "")))
    for n in root.iter("{*}ol", "{*}ul"):
        symbol, first = _scl(n, "symbol"), _scl(n, "start")
        for at, li in enumerate(n.iterchildren("{*}li"), int(first) if first.isdigit() else 1):
            own = _scl(li, "symbol")
            li.set("sign", _counted(symbol, at) if own in ("", "dash", "dot") and not _counted(own, at) else _counted(own, at) if own in ("dash", "dot") else own)
    _notes(root)
    for e in list(root.iter()):
        if e.getparent() is None or not isinstance(e.tag, str):
            continue
        name = _name(e)
        if name.startswith("JOLUX") and not any(_name(a) == "meta" for a in e.iterancestors()):
            _drop(e)
        elif name in _DROPPED or name != "article" and e.get("style") == "del":
            for told in list(e.iter("{*}authorialNote")):  # the note says who struck the words out
                told.tail = None
                e.addprevious(told)
            _drop(e)
    _mentions(root)
    _loose(root)
    for e in list(root.iter()):
        name = _name(e)
        if any(_name(a) == "authorialNote" for a in e.iterancestors()):
            continue
        if name in _HOLDERS or name == "p" and any(_name(d) in _BLOCK for d in e.iterdescendants() if not any(_name(a) == "authorialNote" for a in d.iterancestors())):
            _wrap(e)
            if name == "p":
                e.tag = _tag(e, "div")
        if name == "li":
            e.tag = _tag(e, "item")
            if e.get("sign"):
                e.insert(0, _make(e, "num", e.get("sign")))
    for a in root.iter("{*}article"):
        if (number := a.find("{*}num")) is not None and not any(_name(x) == "embeddedStructure" for x in a.iterancestors()):
            told = list(number.iter("{*}authorialNote"))
            label = re.sub(r"(?<=\d) (?=(?:er|bis|ter|quater)\b)", "", words(number)).strip(" .«»")
            for child in list(number):
                number.remove(child)
            number.text = label
            for t in told:
                t.tail = None
                number.append(t)
    for a in root.iter("{*}attachment"):
        a.tag = _tag(a, "component")
        if a.find("{*}heading") is None and (title := a.find(".//{*}longTitle")) is not None:
            a.insert(0, _make(a, "heading", words(title)))
    return root


def _kept(e: Any) -> str:
    """The words of an element that are not struck out."""
    return "".join([e.text or "", *("" if _name(c) == "del" else _kept(c) for c in e), *(c.tail or "" for c in e)])


def _loose(root: Any) -> None:
    """A mention that stands between the articles is about the part it stands in: it goes to the title of that part."""
    for e in list(root.iter("{*}alinea")):
        parent = e.getparent()
        notes = list(e.iter("{*}authorialNote"))
        if notes and not words(e) and _name(parent) in ("book", "title", "chapter", "section", "subsection", "part"):
            if (head := next(parent.iterchildren("{*}heading", "{*}num"), None)) is not None:
                for n in notes:
                    n.tail = None
                    head.append(n)
            _drop(e)


# ---------------- the act a number names ----------------


@dataclass(frozen=True)
class Changer:
    """An act that the register names as one that modifies this one."""

    id: str  # loi/2024/07/23/a311
    starts: str  # "" when none is given


@dataclass(frozen=True)
class Act:
    id: str
    uri: str
    state: str
    born: str
    starts: str
    ends: str
    files: dict[str, str] = field(default_factory=dict, hash=False)  # of the act as it was published
    title: str = ""

    def status(self, day: str) -> tuple[str, str]:
        """(state on a day, what the heading has to say about it)."""
        if self.starts and day < self.starts:
            if self.born and day < self.born:
                return "not_published", "NOT YET IN FORCE on this date: the act was not passed yet"
            return "not_yet_in_force", f"NOT YET IN FORCE on this date: the act starts {self.starts}"
        if self.ends and self.ends < day and self.state.startswith("no-longer"):
            return "not_in_force", f"ACT NOT IN FORCE: it ended on {self.ends}"
        if self.ends == day:
            return "unknown", "CHECK: Legilux gives this day as the end of the act, sometimes as the last day in force and sometimes as the first one after it"
        if self.starts and (self.state == "in-force" and not self.ends or self.ends > day):
            return "in_force", ""
        why = {"not-yet-in-force": "is not yet in force", "in-force": "is called in force by Legilux, although it ended" if self.ends else "has no day of entry into force on Legilux"}
        return "unknown", f"CHECK: this act {why.get(self.state) or ('is no longer in force, and Legilux gives no day' if self.state else 'has no state on Legilux')}"


def _act(number: str) -> tuple[Act, list[Version]]:
    """The act of a number, with its consolidated versions. A code hangs on the law that brought it in and goes by its name."""
    site = _site()
    uri = LEG + number
    if number.startswith("code/"):
        rows = site.ask(f'SELECT DISTINCT ?act {{ ?version a jolux:Consolidation ; jolux:isMemberOf ?act . FILTER(STRSTARTS(STR(?version), "{uri}/")) }}')
        if len(rows) != 1:
            die(f"Legilux has no {number.replace('/', ' ')}. Find it with `fazan search --in lu WORDS`", EXIT_NOT_FOUND, tool=TOOL)
        uri = rows[0]["act"]
    versions = site.versions(uri, "FRA", "jolux:Consolidation")
    rows = site.ask(f"""SELECT DISTINCT ?state ?born ?starts ?ends {{ VALUES ?act {{ <{uri}/jo> }} ?act a jolux:Act . OPTIONAL {{ ?act jolux:inForceStatus ?state }}
        OPTIONAL {{ ?act jolux:dateDocument ?born }} OPTIONAL {{ ?act jolux:dateEntryInForce ?starts }} OPTIONAL {{ ?act jolux:dateNoLongerInForce ?ends }} }}""")
    if not rows and not versions:
        die(f"Legilux has no act with the number lu/{number}. Find it with `fazan search --in lu WORDS`", EXIT_NOT_FOUND, tool=TOOL)
    code = next((found[1] for v in reversed(versions) if (found := re.match(rf"{LEG}(code/\w+)/", v.uri))), "")
    row = rows[0] if rows else {}
    title, files = site.published([uri + "/jo"], "FRA").get(uri + "/jo", ("", {}))
    return Act(f"lu/{code or uri.removeprefix(LEG)}", uri, row.get("state", "").rpartition("/")[2], day8(row.get("born", "")), day8(row.get("starts", "")), day8(row.get("ends", "")), files, _title(title)), versions


def _title(title: str) -> str:
    return re.sub(r"^Version (?:consolidée|rectifiée)[^:]*:\s*", "", plain_title(title.replace("\\n", " ")))


def _web(uri: str) -> str:
    return uri.replace(DATA, WEB, 1)


# ---------------- provisions by the name people give them ----------------


def _number(article: str) -> str:
    """l121-6 for "Art. L. 121-6, paragraphe 2", "" when no single article is named."""
    said = re.sub(r"^\s*art(?:icles?)?\b\.?", "", article.strip(), flags=re.I)
    said = re.sub(r"\s*(?:\(|,|\b(?:par(?:agraphe)?|al(?:inéa)?|point|lettre|phrase)\b\.?\s|§).*$", "", said, flags=re.I)
    key = re.sub(r"(?<=\d)er$", "", re.sub(r"[\s_.^]+", "", said).lower())
    return key if re.fullmatch(r"(?:[lrd])?\d+(?:-\d+)*[a-z]*(?:-\d+)*", key) else ""


def _order(key: str) -> list[tuple[int, str]]:
    """2 < 2bis < 2ter < 3, 121-9 < 121-10."""
    out = []
    for digits, letters in re.findall(r"(\d+)([a-z]*)", key.lstrip("lrd")):
        out.append((int(digits), _law.LATIN.get(letters, letters)))
    return out


def _covers(label: str, key: str) -> bool:
    """Whether "Art. 17 à 20" or "Art. 367-2. et Art. 367-3" holds this article."""
    parts = re.split(r"\s+(à|et|,)\s+", label)
    keys = [_number(p) for p in parts[::2]]
    if len(keys) < 2 or not all(keys):
        return False
    return key in keys or any(sign == "à" and _order(a) <= _order(key) <= _order(b) for a, sign, b in zip(keys, parts[1::2], keys[1:]))


def units_of(text: Text, article: str) -> list[Unit]:
    """The article, or an annex: "5", "2bis", "L. 121-6", "Annexe 1", "Annexe 1 Art. 2"."""
    if key := _number(article):
        own = [u for u in text.units if u.part is None and _name(u.node) == "article"]
        found = [u for u in own if key in (_number(u.label), _number(u.id.removeprefix("art_").replace("_", " ")))] or [u for u in own if _covers(u.label, key)]
        return [u for u in found if not u.node.get("struck")] or found
    if exact := [u for u in text.units if u.id == article]:
        return exact
    named = re.fullmatch(r"(?P<part>\D.*?)(?:[\s,]+art\w*\.?\s*(?P<article>\d+\s*\w*))?", article.strip(), re.I)
    asked = re.findall(r"\w+", named["part"].lower()) if named else []
    parts = [u for u in text.units if u.part is not None and asked and set(asked) <= set(re.findall(r"\w+", part_title(u.part).lower()))]
    inner = _number(named["article"]) if named and named["article"] else ""
    return [u for u in parts if _number(u.label.rpartition(", ")[2]) == inner] if inner else parts


# ---------------- the wording on a day ----------------


@dataclass(frozen=True)
class Wording:
    state: str
    printed: str
    plain: str
    units: tuple[Unit, ...] = ()
    text: Text | None = None
    version: Version | None = None
    unread: str = ""  # why the words of this day are not known here
    doubts: tuple[str, ...] = ()


def version_of(act: Act, versions: list[Version], day: str) -> tuple[Version | None, str]:
    """(the version of a day, why there is none that can be read). The end that Legilux gives is the first day of the next one."""
    iso = _law._iso_date
    if act.status(day)[0] == "not_in_force":
        day = max((v.begins for v in versions if v.begins <= act.ends), default=day)
    begun = [v for v in versions if v.begins <= day]
    if not begun:
        first = _xml(act.files) or _pdf(act.files) or _web(act.uri)
        return None, f"Legilux has no consolidated text of the act for {iso(day)}" + (f": its first one is of {iso(versions[0].begins)}. The act as it was first published is {first}" if versions else "")
    last = begun[-1]
    if last.ends and last.ends <= day:
        return None, f"the last consolidated text of the act before {iso(day)} ends on {iso(last.ends)}, and none follows it for this day"
    if len(begun) > 1 and begun[-2].begins == last.begins:
        return None, f"Legilux has two texts of the act that both begin on {iso(last.begins)}"
    if not _xml(last.files):
        return None, f"the text for {iso(day)} (version of {iso(last.begins)}) cannot be read by this program: open the official file {_pdf(last.files) or _web(last.uri)}"
    return last, ""


def _state(unit: Unit) -> tuple[str, str]:
    """(state of a provision in the version of a day, mark)."""
    said = " ".join(re.sub(r"\([\s.…]*\)", "", " ".join(unit.lines)).split())
    if unit.node.get("struck"):
        return "not_in_force", "NOT IN FORCE on this date: repealed, Legilux strikes it out"
    if _REPEALED.fullmatch(said):
        return "not_in_force", "NOT IN FORCE on this date: repealed"
    if not re.search(r"\w", said):
        return "not_in_force", "NOT IN FORCE on this date: Legilux prints no words"
    return "in_force", ""


def _printed(unit: Unit, marks: Iterable[str]) -> str:
    notes = list(dict.fromkeys(f"{NOTE}{f'at {n.place}: ' if n.place else ''}{n.text}" for n in unit.notes))
    body = [] if unit.node.get("struck") else unit.lines
    return "\n".join([heading(f"{unit.id} — {unit.label}{f': {unit.title}' if unit.title else ''}", filter(None, marks)), *(body or ["[no words on this date]"]), "", *notes]).rstrip()


def _label(article: str) -> str:
    return f"Art. {re.sub(r'^([lrd])', lambda m: m[1].upper() + '. ', _number(article))}" if _number(article) else article


def _none(article: str, state: str, mark: str, **more: Any) -> Wording:
    name = re.sub(r"\W+", "_", article).strip("_")
    return Wording(state, heading(f"{name} — {_label(article)}", [mark]) + "\n[no words on this date]", state, **more)


@dataclass
class Book:
    """An act with its versions. Each text is fetched once."""

    act: Act
    versions: list[Version]
    texts: dict[str, Text] = field(default_factory=dict)

    @cached_property
    def changers(self) -> list[Changer]:
        rows = _site().ask(f"SELECT DISTINCT ?by ?starts {{ VALUES ?act {{ <{self.act.uri}/jo> <{self.act.uri}> }} ?by jolux:modifies ?act . OPTIONAL {{ ?by jolux:dateEntryInForce ?starts }} }}")
        return sorted({Changer(_named(r["by"]) or r["by"].removeprefix(LEG), day8(r.get("starts", ""))) for r in rows}, key=lambda c: (c.starts, c.id))

    def text(self, address: str) -> Text:
        if address not in self.texts:
            read = _site().text(address)
            self.texts[address] = replace(read, root=prepared(read.root))
        return self.texts[address]

    def title(self) -> str:
        """The name of the act: a code is called by the one in its text."""
        for text in self.texts.values():
            if self.act.id.startswith("lu/code/") and "/code/" in text.url and (said := text.root.find(".//{*}preface/{*}longTitle")) is not None:
                return _title(re.sub(r"\s*CETTE VERSION.*", "", words(said)))
        return self.act.title or self.act.id

    def read(self, text: Text, version: Version, units: Iterable[Unit], day: str) -> Wording:
        state, mark = self.act.status(day)
        first = "" if self.versions else f"CHECK: as the act was first published, changes made by {_law._iso_date(day)} are not in it"
        printed, plain, states = [], [], []
        for u in units:
            own, told = _state(u)
            states.append(own)
            printed.append(_printed(u, [mark, told, first, f"text of the act since {version.begins}" if own == "in_force" and not first else ""]))
            plain += [own, re.sub(r"[\s|«»“”]+", "", "".join(u.lines))]  # older files set changed words in « »
        state = state if state != "in_force" else "in_force" if "in_force" in states else "not_in_force"
        unread = f"Legilux has no consolidated text of this act: only the words as first published are shown, and nothing says whether they still held on {_law._iso_date(day)}. {self.told_changes(day)}" if first else ""
        return Wording(state, "\n\n".join(printed), "\n".join([state, *plain]), tuple(units), text, version, unread, (mark.removeprefix("CHECK: "),) if mark.startswith("CHECK") else ())

    def told_changes(self, day: str) -> str:
        by = [c for c in self.changers if c.starts <= day]
        return f"Acts that changed it by then: {', '.join(_web(LEG + c.id) for c in by[-5:])}{f' and {len(by) - 5} before' if len(by) > 5 else ''}" if by else "The register names no act that changed it, but it is not complete"

    def held(self, day: str) -> tuple[Version | None, str]:
        """The version of a day. An act that was never consolidated has the one text it was published with."""
        if self.versions:
            return version_of(self.act, self.versions, day)
        if _xml(self.act.files):
            return Version(self.act.uri + "/jo", self.act.starts, "", self.act.files), ""
        return None, f"Legilux has no consolidated text of this act, only the words as first published, which cannot be read by this program: open {_pdf(self.act.files) or _web(self.act.uri)}. {self.told_changes(day)}"

    def wording(self, article: str, day: str) -> Wording:
        state, mark = self.act.status(day)
        if state in ("not_published", "not_yet_in_force"):
            return _none(article, state, mark)
        version, why = self.held(day)
        if version is None:
            w = _none(article, "unknown", "CHECK: the words of this date could not be read, see the open point", unread=why)
            # Two days that could not be read must never look like two days with the same words.
            return replace(w, printed=w.printed.replace("[no words on this date]", f"[the words of {_law._iso_date(day)} could not be read]"))
        text = self.text(_xml(version.files))
        if units := units_of(text, article):
            return self.read(text, version, units, day)
        if not self.versions:
            return _none(article, "unknown", "CHECK: the act as first published has no such provision", text=text, version=version, unread=f"the act as first published has no {_label(article)}, and Legilux has no later text. {self.told_changes(day)}")
        return _none(article, "not_in_force", "NOT IN FORCE on this date: the act has no such provision in the version of this date", text=text, version=version)

    def pending(self, version: Version, day: str) -> list[Changer]:
        """Acts that changed this one after the version began and by the day, so that its text cannot hold them."""
        return [c for c in self.changers if version.begins < c.starts <= day]

    def lacks(self, text: Text) -> list[str]:
        """What the title of a text says is missing from it."""
        heads = [*text.root.iter("{*}longTitle"), *(j for j in text.root.iter("{*}jolux") if _scl(j, "name") == "title")]
        said = [found[0] for h in heads if (found := _LACKS.search(" ".join("".join(h.itertext()).split())))]
        return [f"the title of this text says: it {said[0]}"] if said else []

    def page(self, version: Version | None, unit: Unit | None = None) -> str:
        return _web(version.uri if version else self.act.uri) + (f"#{unit.id}" if unit else "")


# ---------------- changes and rules ----------------


def _named(href: str) -> str:
    """The act an address leads to: loi/2024/07/23/a311."""
    found = re.search(r"eli/etat/leg/(\w+/\d{4}/\d\d/\d\d/\w+)", href)
    return found[1] if found else ""


def _by(notes: Iterable[Note]) -> set[str]:
    return {act for n in notes for _, href in n.refs if (act := _named(href))}


def _own_words(unit: Unit) -> str:
    """The words of a provision without those it puts into another act."""
    node = deepcopy(unit.node)
    for e in list(node.iter("{*}embeddedStructure", "{*}embeddedText")):
        if e.getparent() is not None:
            _drop(e)
    return words(node)


def _is_rule(unit: Unit) -> bool:
    return bool(any(_FINAL.search(h) for h in unit.headings) or _APPLIES.search(_own_words(unit))) and _state(unit)[0] == "in_force"


def _tells_of(text: Text, key: str) -> bool:
    """Whether a changing act names this article, alone or inside "articles L. 121-1 à L. 121-9"."""
    whole = " ".join(words(u.node) for u in text.units)
    one = r"(?:[LRD]\.? ?)?\d+(?:-\d+)*(?: ?(?:er|bis|ter|quater|quinquies|sexies|septies|octies|nonies|decies))?(?:-\d+)*"
    for first, last in re.findall(rf"(?<![\w-])({one})(?:\.? à (?:l['’]article )?({one}))?(?![\w-])", whole):
        a, b = _number(first), _number(last)
        if key.lstrip("lrd") in (a.lstrip("lrd"), b.lstrip("lrd")) or a and b and _order(a) <= _order(key) <= _order(b):
            return True
    return False


# ---------------- commands ----------------


def find_laws(query: str) -> list[dict[str, str]]:
    """Laws by the words of their title. Those with a consolidated text, the codes among them, come first."""
    said = [w for w in re.findall(r"[\w.-]+", query.lower()) if len(w) > 1]
    if not said:
        return []
    has = " && ".join(f"CONTAINS(LCASE(STR(?title)), {quoted(w)})" for w in said)
    french = f"?text jolux:language <{LANGUAGE}FRA> ; jolux:title ?title . FILTER({has})"
    kept = _site().ask(f"SELECT DISTINCT ?act ?version ?title {{ ?version a jolux:Consolidation ; jolux:isMemberOf ?act ; jolux:isRealizedBy ?text . {french} }}")
    acts = _site().ask(f"""SELECT DISTINCT ?act ?title ?state ?ends {{ ?jo a jolux:Act ; jolux:isMemberOf ?act ; jolux:isRealizedBy ?text . {french}
        OPTIONAL {{ ?jo jolux:inForceStatus ?state }} OPTIONAL {{ ?jo jolux:dateNoLongerInForce ?ends }} }} ORDER BY DESC(CONTAINS(STR(?act), "/loi/")) STRLEN(STR(?title)) LIMIT {FOUND}""")
    if len(acts) == FOUND:
        info(f"more than {FOUND} acts have these words in their title: add a word when the one you want is not here", tool=TOOL)
    out: dict[str, tuple[Any, dict[str, str]]] = {}
    for r in sorted(kept, key=lambda r: r["version"], reverse=True):  # the newest title of each
        code = re.match(rf"{LEG}(code/\w+)/", r["version"])
        title = _title(re.sub(r"\s*CETTE VERSION.*", "", plain_title(r["title"].replace("\\n", " "))))
        out.setdefault(r["act"], ((0, not code, len(title)), {"id": f"lu/{code[1] if code else r['act'].removeprefix(LEG)}", "title": title, "citation_url": _web(r["act"] if not code else LEG + code[1])}))
    for r in acts:
        over = r.get("state", "").rpartition("/")[2].startswith("no-longer")
        ended = {"vigencia_agotada": "S", "ended": day8(r.get("ends", ""))} if over else {}
        if r["act"] in out:
            rank, row = out[r["act"]]
            out[r["act"]] = ((1 if over else rank[0], *rank[1:]), row | ended)
        elif _named(r["act"]):
            title = _title(r["title"])
            rank = (3 if over else 2, bool(re.search(r"\bmodifi(?:ant|cation)\b|\babrog", title, re.I)), "/loi/" not in r["act"], len(title))
            out[r["act"]] = (rank, {"id": f"lu/{r['act'].removeprefix(LEG)}", "title": title, "citation_url": _web(r["act"]), **ended})
    return [row for _, row in sorted(out.values(), key=lambda o: o[0])]


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"No act on Legilux has {a.query!r} in its title: try other French words, with their accents", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def _request(a: argparse.Namespace) -> tuple[Book, str]:
    found = recognise(a.id)
    if found is None or found.source != "lu":
        die(f"{a.id!r} is not a Luxembourg law: write lu/ and the end of its address on legilux.public.lu, such as lu/loi/2006/09/21/n1 or lu/code/travail. Find it with `fazan search --in lu WORDS`", EXIT_USAGE, tool=TOOL)
    anchor = re.sub(r"^[#/](?:art_)?", "", found.provision).replace("_", " ")
    return Book(*_act(found.id.removeprefix("lu/"))), a.article or anchor


def _missing(book: Book, article: str, read: Iterable[Wording]) -> None:
    """Ends the run when no version read has the provision."""
    texts = [w for w in read if w.version]
    if texts and not any(w.units for w in texts):
        old = " Some days could not be read by this program." if any(w.unread for w in read) else ""
        die(f"{book.act.id} has no provision {article!r} in the text of {', '.join(sorted({_law._iso_date(w.version.begins) for w in texts}))}.{old} Look at {book.page(None)}", EXIT_NOT_FOUND, tool=TOOL)


def cmd_text(a: argparse.Namespace) -> None:
    book, article = _request(a)
    act = book.act
    dated = re.search(r"/(\d{8})(?=[/#]|$)", a.id)  # the day of an address counts
    day = _law._check_date8(a.as_of or (dated[1] if dated else None), "--as-of") or _law._today8()
    if act.status(day)[0] in ("not_published", "not_yet_in_force"):
        die(f"{act.id} was not in force on {_law._iso_date(day)}: it starts on {_law._iso_date(act.starts)}", EXIT_NOT_FOUND, tool=TOOL)
    version, why = book.held(day)
    if version is None:
        die(f"{act.id}: {why}. This does not say that the act was not in force", EXIT_UPSTREAM, tool=TOOL)
    text = book.text(_xml(version.files))
    if article:
        found = book.wording(article, day)
        if not found.units:
            _missing(book, article, [found, *([book.wording(article, _law._today8())] if day != _law._today8() else [])])
    else:
        found = book.read(text, version, text.units, day)
        if not found.units:
            die(f"Legilux sent a text of {act.id} without any provision; open {book.page(version)}", EXIT_UPSTREAM, tool=TOOL)
    missing = [*book.lacks(text), *(f"{_web(LEG + c.id)}, in force from {_law._iso_date(c.starts)}" for c in book.pending(version, day))]
    label = found.units[0].label if article and found.units else article
    gaps = [*filter(None, [found.unread]), *found.doubts]
    for told in (*(f"NOT IN THIS TEXT: {m}" for m in missing), *gaps, *([] if found.state == "in_force" else [found.state.replace("_", " ").upper()])):
        info(f"WARNING: {act.id}: {told}", tool=TOOL)
    page = book.page(version, found.units[0] if article and found.units else None)
    what = f"version of the act from {_law._iso_date(version.begins)}" if book.versions else "the act as it was first published"
    head = [f"# {book.title()}{f', {label}' if article else ''}", "", f"- **Act:** `{act.id}`", f"- **Citation URL:** {page}", f"- **Text of:** {_law._iso_date(day)}, {what}", f"- **Source:** {_law.CREDITS['lu']}"]
    head += [f"- **WARNING, not in this text:** {m}" for m in missing] + [f"- **WARNING:** {g}" for g in gaps]
    write_artifact(
        a.out,
        safe_filename(f"{act.id}{f'_{label}' if article else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", found.printed]) + "\n",
        kind="law",
        source_url=text.url,
        retrieved_at=text.retrieved,
        source_bytes=text.body,
        citation_url=page,
        version_or_as_of=day,
        # Of an act that was never consolidated nobody says whether its first wording still holds.
        extra={"id": act.id, "jurisdiction": "lu", "official": True, "article": label or None, "act_status": found.state, "gaps": gaps, "unmerged_changes": missing or ([] if book.versions else None)},
    )


def _changing(book: Book, texts: list[Text], units: list[Unit], key: str, recent: str, last: str) -> tuple[list[Changer], dict[str, Text]]:
    """(the acts of the register that wrote these words, those of them that were read to know it).

    The editors name the act beside the words. They do not always: then the day the article is dated from leads to the acts of
    that day, if they name the article. That day alone proves nothing: it is often the day the file was first made."""
    window = [c for c in book.changers if recent < c.starts <= last]
    named = _by(n for u in units for n in (*u.notes, *u.notes_above))
    sure = [c for c in window if c.id in named]
    since = {day8(u.node.get("since", "")) for u in units}
    maybe = [c for c in window if c not in sure and c.starts in since][-MAX_RULES:]
    files = _site().published([f"{LEG}{c.id}/jo" for c in maybe], "FRA")
    read = {c.id: book.text(_xml(f)) for c in maybe if _xml(f := files.get(f"{LEG}{c.id}/jo", ("", {}))[1])}
    return sorted([*sure, *(c for c in maybe if c.id in read and _tells_of(read[c.id], key))], key=lambda c: (c.starts, c.id)), read


def _rules(book: Book, near: list[Changer], first: str) -> tuple[list[tuple[str, str, list[str]]], dict[str, bool]]:
    """([(changing act, title, its provisions on the start)], what could not be read)."""
    gaps: dict[str, bool] = {}
    newest = near[::-1]
    if left := newest[MAX_RULES:]:
        gaps[f"these acts, which changed the provision, were not read: {', '.join(_web(LEG + c.id) for c in left)}"] = False
    found = _site().published([f"{LEG}{c.id}/jo" for c in newest[:MAX_RULES]], "FRA")
    out = []
    for c in newest[:MAX_RULES]:
        title, files = found.get(f"{LEG}{c.id}/jo", ("", {}))
        if not _xml(files):
            gaps[f"{_title(title) or c.id}, which changed the provision from {_law._iso_date(c.starts)}, cannot be read by this program: look for its transitional provisions in {_pdf(files) or _web(LEG + c.id)}"] = c.starts > first
            continue
        out.append((f"lu/{c.id}", _title(title), [_printed(u, []) for u in book.text(_xml(files)).units if _is_rule(u)]))
    return out, gaps


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    book, article = _request(a)
    act = book.act
    if not article:
        die(f"which provision? For example `fazan compare {act.id} 1` or `fazan compare {act.id} \"Annexe 1\"`", EXIT_USAGE, tool=TOOL)
    iso = _law._iso_date
    key = _number(article)
    found = {day: book.wording(article, day) for day in sorted(set(days.values()))}
    _missing(book, article, found.values())
    first, last = min(found), max(found)
    recent = str(int(first) - applicable.RECENT)
    units = [u for w in found.values() for u in w.units]
    label = next((u.label for w in reversed(found.values()) for u in w.units), _label(article)) if len({u.key for u in units}) < 2 or key else article
    texts = list({w.text.url: w.text for w in reversed(found.values()) if w.text}.values())
    near, _ = _changing(book, texts, units, key, recent, last)

    gaps: dict[str, bool] = {}
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
        if w.unread:
            gaps[f"{w.unread.rstrip('.')}. Compare it by eye"] = True
        gaps |= {f"on {iso(day)}: {doubt}": False for doubt in w.doubts}
        if w.version and book.versions:
            gaps |= {f"the text for {iso(day)} is not complete: {m}": True for m in book.lacks(w.text)}
            for c in book.pending(w.version, day):
                files = _site().published([f"{LEG}{c.id}/jo"], "FRA").get(f"{LEG}{c.id}/jo", ("", {}))[1]
                silent = bool(key and _xml(files)) and not _tells_of(book.text(_xml(files)), key)
                gaps[f"the text for {iso(day)} does not hold the changes by {_web(LEG + c.id)}, in force from {iso(c.starts)}" + (", which does not name this provision: see whether it changes a whole chapter" if silent else ": read it")] = not silent
    gaps |= {f"the register names a change by {_web(LEG + c.id)} without a date: read when it starts": False for c in book.changers if not c.starts}
    names = {day: [n for n, d in days.items() if d == day] for day in found}
    body = [line for printed, same in by_words.items() for line in (*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", printed, "")]

    read = [(day, w) for day, w in found.items() if not w.unread]
    for (before, one), (after, two) in zip(read, read[1:]):
        if one.version and two.version and one.plain != two.plain and not any(before < c.starts <= after for c in near):
            between = [_web(LEG + c.id) for c in book.changers if before < c.starts <= after]
            listed = f". These acts changed the law between them: {', '.join(between[-6:])}{f' and {len(between) - 6} earlier ones' if len(between) > 6 else ''}" if between else ""
            gaps[f"the words of {iso(before)} and {iso(after)} are not the same, and Legilux does not say which act changed them{listed}"] = False
    notes = []
    if later := sorted({v.begins for v in book.versions if v.begins > days["today"]}):
        notes.append(f"Legilux has a text of the act from {iso(later[0])} on already: what it says of this provision is not shown here")

    changed = {c.id for c in near}
    young = bool(act.starts) and act.starts > recent
    own: dict[str, Unit] = {}
    for u in (u for t in texts for u in t.units):
        if u.key not in own and u.key not in {x.key for x in units} and (young or changed & _by((*u.notes, *u.notes_above))) and _is_rule(u):
            own[u.key] = u
    others, unread = _rules(book, near, first)
    gaps |= unread
    title = book.title()
    rules = [(act.id, title, [_printed(u, []) for u in own.values()]), *others]
    # A rule that names a day after the first event can still send the case to the older words, however equal they are.
    said = "\n".join(line for _, _, held in rules for part in held for line in part.splitlines() if not line.startswith((">", "#")))
    page = book.page(found[last].version, next(iter(found[last].units), None))
    return applicable.Comparison(
        act=act.id,
        article=label,
        title=f"{title}, {label}",
        body=[*body, RULES, "", *(line for law, name, held in rules if held for line in (f"## {law}: {name}", "", *(part + "\n" for part in held)))],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({w.plain for _, w in read}) > 1 or bool(near) and any(first < d for d in applicable.rule_dates(said)),
        changing_acts=[{"id": law, "rules": len(held)} for law, _, held in rules if held],
        gaps=gaps,
        source_url=texts[0].url if texts else page,
        citation_url=page,
        notes=notes,
        recent=[law for law, _, held in rules if held],
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("lu", help="Luxembourg law from Legilux: codes, laws and grand-ducal regulations, in French").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by the French words of its title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day (acts with a consolidated text)")
    p.add_argument("id", help="lu/code/travail, lu/loi/2006/09/21/n1, or an address on legilux.public.lu")
    p.add_argument("--article", help='5, 2bis, "L. 121-6", "Annexe 1"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the transitional provisions", comparison)
    p.add_argument("id")
    p.add_argument("--article")
