"""British Columbia, for `ca_provinces`: BC Laws, by its documented interface CiviX. It has today's text of an act as XML and a second
document, "Point in Time", with every change since 6 September 2000: its day, and the words it replaced.

The text of an earlier day is today's text with the later changes taken back, the newest first. Only changes whose note says exactly
which part they are about are taken back; any other later change to a section leaves the day open. A comparison tells the reader when
the words were put together this way."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from functools import cached_property
import html.entities
import re
from typing import Any, Iterator

from lxml import etree

from fazan import _law
from fazan.ca_provinces import Change, Law, Page, Unit, Wording, broken, covers, day_of, find, flat, not_yet, over, ranked, slug, unknown
from fazan.regions import Region

SITE = "https://www.bclaws.gov.bc.ca/civix/"
TEXTS = f"{SITE}document/id/complete/statreg/"
FROM = "20000906"  # "PIT covers changes made from September 6, 2000"
_KINDS = ["section", "subsection", "definition", "paragraph", "subparagraph", "clause", "subclause"]  # each stands inside one before it


class Unclear(Exception):
    """The source does not say what to do in a way the program can follow."""


# ---------------- a section as a tree ----------------


@dataclass
class Part:
    kind: str
    num: str = ""  # of a definition the word it defines
    title: str = ""
    inside: list[Any] = field(default_factory=list)  # words and smaller parts, in order

    def parts(self) -> list["Part"]:
        return [x for x in self.inside if isinstance(x, Part)]

    def copy(self) -> "Part":
        return Part(self.kind, self.num, self.title, [x.copy() if isinstance(x, Part) else x for x in self.inside])

    def lines(self) -> Iterator[str]:
        held = f"({self.num})" if self.num and self.kind not in ("section", "definition") else ""
        for x in self.inside:
            if isinstance(x, Part):
                below = list(x.lines())
                if held and below:  # "(1)" and "(a) the words" without words between them
                    below[0], held = f"{held} {below[0]}", ""
                yield from below
            else:
                yield flat(f"{held} {x}")
                held = ""
        if held:
            yield held


def _words(e: Any) -> str:
    out = e.text or ""
    for child in e:
        if isinstance(child.tag, str):
            name = etree.QName(child).localname
            told = _words(child)
            if name == "br":
                told = " "
            elif name == "desc":  # "section 47 [landlord's notice: cause]": the Interpretation Act, s. 11, says that it is no part of the act
                told = ""
            elif name in html.entities.name2codepoint and not told.strip():
                told = chr(html.entities.name2codepoint[name])  # <in:eacute/>
            elif name == "term":
                told = f'"{flat(told)}"'
            elif name == "sup":
                told = f"^{told}"
            elif name in ("graphic", "image", "img", "math", "formula"):
                told = f" [IMAGE {child.get('id') or name}: see the page] "
            out += told
        out += child.tail or ""
    return out


def _line(e: Any) -> str:
    return re.sub(r" +([,;.:)])", r"\1", flat(_words(e)))


def _table(e: Any) -> list[str]:
    rows = (" | ".join(flat(_words(cell)) for cell in row if isinstance(cell.tag, str)) for row in e.iter("{*}trow", "{*}row"))
    return [row for row in rows if row.strip(" |")]


def _part(e: Any) -> Part:
    """An element as a part. The older notes write the same names without a namespace, as `subsectionnumber` and `subsectiontext`."""
    kind = etree.QName(e).localname
    out = Part(kind)
    for child in e:
        if not isinstance(child.tag, str):
            continue
        name = etree.QName(child).localname
        if name in ("num", f"{kind}number"):
            out.num = flat(_words(child)).strip("()")
        elif name == "marginalnote":
            out.title = flat(_words(child))
        elif name in _KINDS:
            out.inside.append(_part(child))
        elif name == "table":
            out.inside += _table(child)
        elif name == "term" and kind == "definition":
            out.num = flat(_words(child))
            out.inside.append(f'"{out.num}"')
        elif name == "def" and out.inside:
            out.inside[-1] = f"{out.inside[-1]} {_line(child)}"
        elif words := _line(child):
            out.inside.append(words)
    if kind == "definition" and not out.num and (told := e.find(".//{*}term")) is not None:
        out.num = flat(_words(told))
    return _nested(out)


def _nested(p: Part) -> Part:
    """The older notes write the paragraphs of a subsection behind it, not in it."""
    p.inside = nest(p.inside)
    return p


def nest(inside: list[Any]) -> list[Any]:
    out: list[Any] = []
    for x in inside:
        holder = out[-1] if out and isinstance(out[-1], Part) else None
        if isinstance(x, Part) and holder and _KINDS.index(x.kind) > _KINDS.index(holder.kind):
            holder.inside = nest([*holder.inside, x])
        else:
            out.append(x)
    return out


# ---------------- the changes ----------------


_PATH = r"\([\w.]+\)(?: ?\([\w.]+\))*"
_LIST = rf"{_PATH}(?:(?:, | and |, and | to ){_PATH})*"
_DEFINED = r'(?:definitions? of )(?P<terms>"[^"]+"(?:(?:, | and |, and )"[^"]+")*)(?:,? (?:(?:sub)?paragraphs? )?(?P<inner>' + _LIST + r"))?"
_NOTE = re.compile(
    rf"Sections? (?P<number>[\d.]+)(?: (?P<at>{_PATH})(?= definition))?(?: (?:{_DEFINED}|(?P<paths>{_LIST})))? "
    r"(?P<how>BEFORE (?:re-enacted|repealed|self-repealed|amended|replaced)|BEFORE renumbered as section [\d.]+ and BEFORE amended|(?:was|were) (?:added|enacted)) by "
)


def _between(a: str, b: str) -> list[str]:
    """What lies between two numbers of one kind: 4.1 to 4.3, a to d."""
    if re.fullmatch("[a-z]", a) and re.fullmatch("[a-z]", b):
        return [chr(n) for n in range(ord(a) + 1, ord(b))]
    one, two = (re.fullmatch(r"((?:\d+\.)*)(\d+)", n) for n in (a, b))
    if not one or not two or one[1] != two[1]:
        raise Unclear
    return [f"{one[1]}{n}" for n in range(int(one[2]) + 1, int(two[2]))]


def _paths(told: str) -> list[tuple[str, ...]]:
    """(3) and (4); (1) (a) and (b): the second path keeps the beginning of the first."""
    out: list[tuple[str, ...]] = []
    joins = [None, *re.findall(r"(, and | and |, | to )", re.sub(r"\([^()]*\)", "()", told))]
    for join, path in zip(joins, re.split(r", and | and |, | to ", told)):
        nums = tuple(re.findall(r"\(([\w.]+)\)", path))
        if out and len(nums) < len(out[-1]) and not (nums[0][0].isdigit() and not out[-1][len(out[-1]) - len(nums)][0].isdigit()):
            nums = (*out[-1][: len(out[-1]) - len(nums)], *nums)
        if join == " to ":
            if out[-1][:-1] != nums[:-1]:
                raise Unclear
            out += [(*nums[:-1], n) for n in _between(out[-1][-1], nums[-1])]
        out.append(nums)
    return out


@dataclass(frozen=True)
class Undo:
    """A change of the act, with what it takes to go back behind it."""

    about: str  # the sections as the source lists them: "49", "4.4 to 4.9", "Part 5, Division 4"
    note: str
    starts: str  # the day by which it had started, "" when it cannot be read
    early: str  # the first day on which it can have started: the list and its note name two days now and then
    made: str  # the day of the act when it reached into the past
    act: str
    before: tuple[Part, ...] = field(repr=False)
    borrowed: bool = False  # the older words are those of another section: a slip in the list

    def concerns(self, key: str) -> bool:
        """An unclear one counts: it can hide a change."""
        if any(p.kind == "section" and p.num == key for p in self.before):
            return True
        if re.search(r"\b(?:heading|hdg)$", self.about, re.I):
            return False
        numbers = re.sub(r"\b(?:Part|Division|Schedule)s? [\w.]+", "", self.about)
        if re.search(r"\d", numbers):
            return covers(key, re.sub(r"\b(?:sections?|ss?\.)", "", numbers).strip(" ,")) is not False
        if "Schedule" in self.about:
            return key.startswith("schedule")
        return not any(p.kind == "section" for p in self.before)

    def undo(self, key: str, now: Part | None) -> tuple[Part | None, list[tuple[str, ...]]]:
        """(the section before this change, the places it touched; an empty place is the whole section)."""
        whole = [p for p in self.before if p.kind == "section" and p.num == key]
        if self.borrowed:
            raise Unclear
        told = _NOTE.match(self.note)
        if told and told["number"] != key:
            raise Unclear
        if not told:
            # "Sections 1 to 52 were enacted by", "Division 4 of Part 5 BEFORE repealed by"
            if re.search(r"\bsections? [\d., toand]+(?:were|was) enacted by ", self.note, re.I):
                return None, [()]
            if len(whole) == 1 and re.match(r"[^()]* BEFORE (?:repealed|re-enacted) by ", self.note):
                return whole[0].copy(), [()]
            raise Unclear
        added = told["how"].startswith("w")
        if not (told["terms"] or told["paths"]):
            if added:
                return None, [()]
            if len(whole) != 1 or len(self.before) != 1:
                raise Unclear
            return whole[0].copy(), [()]
        if now is None:
            raise Unclear
        base = tuple(re.findall(r"\(([\w.]+)\)", told["at"] or ""))
        if told["terms"]:
            terms = [t.lower() for t in re.findall(r'"([^"]+)"', told["terms"])]
            if told["inner"] and len(terms) > 1:
                raise Unclear
            places = [(*base, terms[0], *p) for p in _paths(told["inner"])] if told["inner"] else [(*base, t) for t in terms]
        else:
            places = _paths(told["paths"])
        after = now.copy()
        if not added and [p.num.lower() for p in self.before] != [p[-1] for p in places]:
            raise Unclear
        for n, place in enumerate(places):
            holder = after
            for step in place[:-1]:
                holder = _one(holder, step)
            if not added and told["how"] == "BEFORE repealed" and not any(p.num.lower() == place[-1] for p in holder.parts()):
                _put_back(holder, self.before[n].copy(), {p[-1] for p in places if p[:-1] == place[:-1]})
                continue
            old = _one(holder, place[-1])
            if not added:
                _is_whole(self.before[n], old)
            at = next(i for i, x in enumerate(holder.inside) if x is old)
            holder.inside[at : at + 1] = [] if added else [self.before[n].copy()]
        # The list tells of an item that came or went, and not always of an "and" or "or" that moved with it.
        for place in {p[:-1] for p in places}:
            old_holder: Part | None = now
            holder = after
            for step in place:
                holder = _one(holder, step)
                old_holder = next((p for p in old_holder.parts() if p.num.lower() == step), None) if old_holder else None
            if not _joined(holder, old_holder):
                raise Unclear
        return after, places


def _ends(p: Part) -> str:
    return (list(p.lines()) or [""])[-1]


def _joined(holder: Part, before: Part | None) -> bool:
    """Whether the "and" or "or" of a list stands where it belongs, behind the last item but one, if the list had one at all."""
    def ands(p: Part) -> list[bool]:
        return [bool(re.search(r"\b(?:and|or)$", _ends(x))) for x in p.parts() if x.kind not in ("subsection", "definition") and "[Repealed" not in _ends(x)]

    now = ands(holder)
    if any(now[:-2]) or now and now[-1]:
        return False
    return len(now) < 2 or now[-2] or not before or not any(ands(before))


def _is_whole(printed: Part, today: Part) -> None:
    """The list prints a part now and then without what stands below it, and does not say so."""
    if not re.search(r"(?:[.;,\]]|\b(?:and|or))$", _ends(printed)):
        raise Unclear
    if today.parts() and not printed.parts() and not printed.lines().__next__().endswith((".", ";", "]")):
        raise Unclear
    for kind in _KINDS[3:]:
        nums = [p.num for p in printed.parts() if p.kind == kind and re.fullmatch(r"[a-z]|\d+", p.num)]
        if kind == "paragraph" and nums != [chr(ord("a") + n) for n in range(len(nums))]:
            raise Unclear


def _one(holder: Part, num: str) -> Part:
    found = [p for p in holder.parts() if p.num.lower() == num]
    if len(found) != 1:
        raise Unclear
    return found[0]


def _put_back(holder: Part, old: Part, restored: set[str]) -> None:
    """A repealed part that today's text prints no more, or only as "(3) and (4) [Repealed 2023-47-66.]"."""
    for at, x in enumerate(holder.inside):
        if isinstance(x, Part) and re.search(r"\W", x.num) and x.kind != "definition" and old.num in (nums := re.findall(r"[a-z]+\b(?:\.\d+)?|\d+(?:\.\d+)*", re.sub(r"\band\b", " ", x.num))):
            if re.search(r"\bto\b", x.num) or not set(nums) <= restored or "Repealed" not in " ".join(x.lines()):
                raise Unclear
            # Those before it stand already in front; the joint line goes with the last of them.
            holder.inside.insert(at, old)
            if old.num == nums[-1]:
                del holder.inside[at + 1]
            return
    if old.kind != "definition":
        raise Unclear
    # Definitions stand in the order of the alphabet, and a repealed one leaves nothing behind.
    defined = [i for i, x in enumerate(holder.inside) if isinstance(x, Part) and x.kind == "definition"]
    if not defined:
        raise Unclear
    holder.inside.insert(next((i for i in defined if holder.inside[i].num.lower() > old.num.lower()), defined[-1] + 1), old)


def _undos(root: Any) -> list[Undo]:
    out = []
    for e in root.iter("change"):
        told = e.find("changenote")
        if told is None:
            out.append(Undo(e.get("section") or "?", "a change without a note", "", "", "", "", ()))
            continue
        note = flat(_words(told))
        named = re.search(r"\beffective ([A-Z][a-z]+ \d{1,2}, \d{4}\b)", note)
        days = {day_of(told.get("eff") or ""), day_of(named[1]) if named else ""} - {""}
        try:
            before = tuple(nest([_part(x) for x in e if isinstance(x.tag, str) and etree.QName(x).localname in _KINDS]))
        except ValueError:
            before = ()
        # Words of another kind beside them, such as a table of its own, are more than the note is followed for.
        more = any(isinstance(x.tag, str) and etree.QName(x).localname not in (*_KINDS, "changenote", "division", "part", "centertext") for x in e)
        if days and "end of the day" in note:
            days.add((date.fromisoformat(_law._iso_date(max(days))) + timedelta(days=1)).strftime("%Y%m%d"))
        out.append(Undo(flat(e.get("section") or "?"), note + " [with parts that are not read]" * more, max(days, default=""), min(days, default=""), day_of(told.get("retro") or ""), flat(e.findtext("changenote/chapnum") or ""), () if more else before))
    return out


# ---------------- the act ----------------


def _root(page: Page, name: str) -> Any:
    if page.status != 200:
        return None
    try:
        root = etree.fromstring(page.body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
    except etree.XMLSyntaxError:
        return None
    return root if etree.QName(root).localname == name else None


def _dirs(region: Region, page: Page) -> list[tuple[str, str]]:
    root = _root(page, "root")
    if root is None:
        broken(region, page, "no list of acts")
    return [(flat(e.findtext("CIVIX_DOCUMENT_TITLE") or ""), e.findtext("CIVIX_DOCUMENT_ID") or "") for e in root if isinstance(e.tag, str)]


class Statute(Law):
    limits = (
        "the regulations of British Columbia are not read here",
        "the words in square brackets that describe a section named in the text are left out: they are no part of the act (Interpretation Act, RSBC 1996, c. 238, s. 11)",
    )

    @staticmethod
    def search(region: Region, query: str) -> list[dict[str, str]]:
        """The search of the site does not find words of titles reliably. Its acts stand in a folder for each first letter: those of the words asked for are read."""
        letters = {title.strip("- ").upper(): number for title, number in _dirs(region, Statute.fetch(region, f"{SITE}content/complete/statreg/"))}
        rows = {}
        for first in list(dict.fromkeys(w[0].upper() for w in re.findall(r"[^\W\d_]\w+", query) if w.lower() not in ("act", "of", "the", "and", "for")))[:4]:
            if not (folder := letters.get(first)):
                continue
            for title, held in _dirs(region, Statute.fetch(region, f"{SITE}content/complete/statreg/{folder}/")):
                # The number of the text is made of the year and the chapter: [SBC 2002] c. 78 is 02078.
                if (cited := re.search(r"\[(?:RS|S)BC (\d{4})\] c\. (\d{1,3})$", title)) and not held.endswith("rep"):
                    number = f"{cited[1][2:]}{int(cited[2]):03d}"
                    rows[number] = {"id": f"{region.code}/{number}", "title": title, "citation_url": f"{TEXTS}{number}_01"}
        return ranked(rows.values(), query)

    def link(self, key: str = "") -> str:
        return f"{TEXTS}{self.number}_01"

    def load(self) -> None:
        self.today = self.get(f"{TEXTS}{self.number}_01/xml")
        if self.today.status == 404:
            self.none()
        root = _root(self.today, "act")
        if root is not None and root.get("isMulti") == "true":  # a long act in several files, and one with all of it
            self.today = self.get(f"{TEXTS}{self.number}_00_multi/xml")
            root = _root(self.today, "act")
        self.sections = {}
        twice = set()
        for e in root.iter("{*}section") if root is not None else ():
            part = _part(e)
            twice |= {part.num} & set(self.sections)
            self.sections[part.num] = part
        named = root is not None and f"{(root.findtext('{*}yearenacted') or '')[2:]}{(root.findtext('{*}chapter') or '').strip():0>3}" == self.number
        if not named or not self.sections or twice:
            self.broken(self.today, f"two sections with one number ({', '.join(sorted(twice))})" if twice else "no usable text")
        self.title = f"{flat(root.findtext('{*}title') or '')}, {'RSBC' if self.number.startswith('96') else 'SBC'} {root.findtext('{*}yearenacted')}, c. {int(self.number[2:])}"
        self.made = day_of(root.findtext("{*}assentedto") or "")
        self.old = int(root.findtext("{*}yearenacted") or 0) < 2000
        self.schedules = {}
        for e in root.iter("{*}schedule"):
            title = flat(" ".join(_words(x) for x in e if isinstance(x.tag, str) and etree.QName(x).localname in ("scheduletitle", "num")))
            told = re.match(r"(?i)schedule(?: [\dA-Z.]+)?(?=\s|$)", title)
            self.schedules[slug(told[0] if told else "Schedule")] = Unit(told[0] if told else "Schedule", lines=("words that are not read here",), left_out=True)
        self.units = [self._unit(p) for p in self.sections.values()] + list(self.schedules.values())
        page = self.get(f"{TEXTS}{self.number}_01")
        told = re.search(r"current to\s+([A-Z][a-z]+ \d{1,2}, \d{4})", flat(re.sub(r"<[^>]+>", " ", page.body.decode("utf-8", "replace")))) if page.status == 200 else None
        if not told:
            self.broken(page, "no day up to which the act is kept")
        self.covered = day_of(told[1])

    @cached_property
    def undos(self) -> list[Undo] | None:
        """The changes. None: the site has no such list for this act."""
        page = self.get(f"{TEXTS}{self.number}_pit/xml")
        if page.status == 404:
            return None
        root = _root(page, "act_pit")
        if root is None or not list(root.iter("change")):
            self.broken(page, "no usable list of changes")
        # Section 63 (2) of the Residential Tenancy Act is listed with the older words of section 62 (2).
        words: dict[str, set[str]] = {}
        for number, p in self.sections.items():
            for one in p.parts():
                words.setdefault(" ".join(one.lines()).partition(" ")[2], set()).add(number)
        out = _undos(root)
        for n, u in enumerate(out):
            for p in u.before:
                text = " ".join(p.lines()).partition(" ")[2]
                if p.kind == "subsection" and len(text) > 60 and words.get(text, set()) - set(re.findall(r"\d+(?:\.\d+)*", u.about)):
                    out[n] = replace(u, borrowed=True)
        return out

    @cached_property
    def _starts(self) -> list[tuple[str, str]]:
        """(sections, day) of the start of an act made since 2000, from its first table of changes."""
        page = self.get(f"{TEXTS}tlc{self.number}/xml")
        root = _root(page, "tlc")
        out = []
        for e in root.iter("cif") if root is not None else ():
            line = e.find("cifline")
            if line is not None and flat(line.findtext("cifchange") or "") == "en":
                out.append((flat("".join(e.find("cifnumber").itertext())), day_of(flat("".join(line.find("cifdate").itertext())))))
        return out

    def _unit(self, p: Part) -> Unit:
        label = re.sub(r"\s*[-–—]\s*", "-", p.num) or "?"
        lines = tuple(p.lines())
        return Unit(label, p.title, lines, left_out=bool(lines) and bool(re.search(r"\bSpent\b", lines[0])) and lines[0].startswith("["))

    def keys(self, day: str) -> list[str]:
        gone = [p.num for u in self.undos or () if u.starts > day for p in u.before if p.kind == "section"]
        return list(dict.fromkeys([u.pid for u in self.units] + gone))

    def changes(self, key: str) -> list[Change]:
        out = []
        for u in self.undos or ():
            if u.concerns(key) and (act := re.match(r"(\d{4}) ?-(\d+)-(.+)", u.act)):
                out.append(Change(f"SBC {act[1]}, c. {act[2]}, s. {act[3]}", act[1], u.starts))
        return out

    def on(self, key: str, day: str) -> Wording | None:
        now = find(self.units, key)
        some = now[0] if now else Unit(key if key[0].isdigit() else key.replace("-", " ").capitalize())
        if self.made and day < self.made:
            return not_yet(some, f"the act was made on {self.made}")
        if some.left_out:
            return unknown(some, f"its words are not read here. Look at {self.link()}")
        if day < FROM:
            return unknown(some, f"the changes that the site lists begin on {_law._iso_date(FROM)}, so {_law._iso_date(day)} is not proven")
        if self.undos is None:
            return Wording("in_force", f"text of the act since {self.covered}", some, page=self.today) if day >= self.covered and now else unknown(some, f"the site has no list of changes of this act, so only today's words are known. Look at {self.link()}")
        mine = [u for u in self.undos if u.concerns(key)]
        if not mine and not now:
            return None
        if dark := [u for u in mine if not u.starts or u.early <= day < u.starts]:
            return unknown(some, f"the day of a change is not certain: {dark[0].note[:300]} Look at {TEXTS}{self.number}_pit")
        later = sorted((u for u in mine if u.starts > day), key=lambda u: u.starts, reverse=True)
        part = self.sections.get(now[0].label) or next((p for p in self.sections.values() if self._unit(p).pid == now[0].pid), None) if now else None
        touched: dict[str, list[tuple[str, ...]]] = {}
        for u in later:
            try:
                part, places = u.undo(key, part)
                before = touched.setdefault(u.starts, [])
                if any(a[: len(b)] == b or b[: len(a)] == a for a in places for b in before):
                    raise Unclear  # two changes of one day to one place: their order is not told
                before += places
            except Unclear:
                return unknown(some, f"it changed after {_law._iso_date(day)}, and the program cannot take this change back by itself: {u.note[:300]} The older words of each change stand at {TEXTS}{self.number}_pit")
        if part is None:
            # Not in the act on this day. Whether it had been there before, a still older change tells.
            return not_yet(some, f"in force from {later[-1].starts}") if later and re.search(r"\b(?:was|were) (?:enacted|added)\b", later[-1].note) else None
        unit = self._unit(part)
        if unit.gone:
            return over(unit, "repealed", self.today)
        since = max((u.starts for u in mine if u.starts <= day), default="")
        mark = f"in force since {since}"
        if not since:
            since = FROM
            mark = f"text of the act since {FROM}"
            if not self.old:
                known = {d for sections, d in self._starts if covers(key, sections)}
                if len(known) != 1 or "" in known:
                    return unknown(unit, f"the act was made after 2000, and the day on which this section started could not be read. Look at the Tables of Legislative Changes at {self.link()}")
                since = known.pop()
                if since > day:
                    return not_yet(unit, f"in force from {since}")
                mark = f"in force since {since}"
        told = [f"{unit.name}: a change that the site dates {_law._iso_date(u.starts)} was made later, on {_law._iso_date(u.made)}, for the time before it: {u.note[:200]}" for u in mine if u.made and u.starts <= day < u.made]
        if any(places != [()] for places in touched.values()):
            told.append(f"{unit.name}: Fazan put the words of {_law._iso_date(day)} together from today's text and the older words that BC Laws prints for each later change. Compare them with {TEXTS}{self.number}_pit")
        return Wording("in_force", mark, unit, open=tuple(told), page=self.today)
