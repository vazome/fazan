"""The official law sites of Switzerland (Fedlex) and Luxembourg (Legilux) keep their data in one model, "jolux", and their
texts in one format, Akoma Ntoso. Here a site is asked for its acts, the versions of an act and the changes of its provisions,
and a text is cut into provisions. What the words of a country mean is told in the module of that country.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
import re
from typing import Any, Callable, Iterable

from lxml import etree

from fazan._http import EXIT_UPSTREAM, RETRIEVED_AT, die

PREFIXES = (
    "PREFIX jolux: <http://data.legilux.public.lu/resource/ontology/jolux#> "
    "PREFIX skos: <http://www.w3.org/2004/02/skos/core#> "
)
LANGUAGE = "http://publications.europa.eu/resource/authority/language/"
MAX_ROWS = 10000  # the server cuts a longer answer off without a word
_XML = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)


def quoted(text: str) -> str:
    """Words of a person as a string of a query."""
    return '"' + re.sub(r'(["\\])', r"\\\1", re.sub(r"[\x00-\x1f]", " ", text)) + '"'


def day8(value: str) -> str:
    return value[:10].replace("-", "")


def plain_title(title: str) -> str:
    """Some titles hold tags: "CO<sub>2</sub>-Gesetz"."""
    return " ".join(re.sub(r"</?\w+>", "", title).split())


# ---------------- the data ----------------


@dataclass(frozen=True)
class Version:
    """An act as it stood from `begins` on. `files`: format -> address, in the language asked for."""

    uri: str
    begins: str
    ends: str  # the last day; "" when none is given
    files: dict[str, str] = field(hash=False)


@dataclass(frozen=True)
class Change:
    """A line of the register: another act changes a provision of this one from a day on ("" when none is given)."""

    provision: str  # art_329g
    by: str  # the address of the changing act
    date: str
    kind: str


@dataclass(frozen=True)
class Site:
    name: str
    endpoint: str
    data: str  # what the addresses in the data begin with
    web: str  # and where the same files may be fetched
    get: Callable[..., tuple[int, bytes, dict[str, str], str]]

    def ask(self, query: str) -> list[dict[str, str]]:
        """The rows of an answer. A server that fails, or stops half-way, ends the run: it never means "nothing found"."""
        status, body, headers, _ = self.get(self.endpoint, params={"query": PREFIXES + " ".join(query.split())}, headers={"Accept": "application/sparql-results+xml"})
        try:
            root = etree.fromstring(body, _XML) if status == 200 else None
        except etree.XMLSyntaxError:
            root = None
        if root is None or etree.QName(root).localname != "sparql":
            die(f"{self.name} did not answer a question about its data (HTTP {status}); try again later", EXIT_UPSTREAM, tool="law")
        rows = [{b.get("name"): "".join(b.itertext()).strip() for b in row.iter("{*}binding")} for row in root.iter("{*}result")]
        if len(rows) >= MAX_ROWS or any(k.lower() == "x-sql-state" for k in headers):
            die(f"{self.name} sent only a part of its answer; try again later", EXIT_UPSTREAM, tool="law")
        return rows

    def versions(self, act: str, language: str, kind: str = "") -> list[Version]:
        """The versions of an act, oldest first, those of the future too. `kind`: where single articles are listed beside them."""
        rows = self.ask(f"""SELECT DISTINCT ?version ?from ?to ?format ?file {{ ?version {f"a {kind} ; " if kind else ""}jolux:isMemberOf <{act}> ; jolux:dateApplicability ?from .
            OPTIONAL {{ ?version jolux:dateEndApplicability ?to }}
            OPTIONAL {{ ?version jolux:isRealizedBy ?text . ?text jolux:language <{LANGUAGE}{language}> ; jolux:isEmbodiedBy ?m . ?m jolux:userFormat ?format ; jolux:isExemplifiedBy ?file }} }}""")
        found: dict[str, Version] = {}
        for r in rows:
            version = found.setdefault(r["version"], Version(r["version"], day8(r["from"]), day8(r.get("to", "")), {}))
            if r.get("file"):
                version.files[r["format"].rpartition("/")[2]] = self.address(r["file"])
        return sorted(found.values(), key=lambda v: (v.begins, v.uri))

    def changes(self, act: str) -> list[Change]:
        """What the register says of the provisions of an act, oldest first."""
        rows = self.ask(f"""SELECT DISTINCT ?to ?by ?date ?kind {{ ?i jolux:impactToLegalResource ?to ; jolux:impactFromLegalResource ?by .
            FILTER(STRSTARTS(STR(?to), "{act}/"))
            OPTIONAL {{ ?i jolux:legalResourceImpactHasDateEntryInForce ?date }} OPTIONAL {{ ?i jolux:legalResourceImpactHasType ?kind }} }}""")
        found = {Change(r["to"].removeprefix(act + "/").partition("/")[0], r["by"], day8(r.get("date", "")), r.get("kind", "").rpartition("/")[2]) for r in rows}
        return sorted(found, key=lambda c: (c.date, c.by, c.provision, c.kind))

    def published(self, acts: Iterable[str], language: str) -> dict[str, tuple[str, dict[str, str]]]:
        """Title and files of acts as the gazette published them."""
        if not (named := " ".join(f"<{act}>" for act in acts)):
            return {}
        rows = self.ask(f"""SELECT DISTINCT ?act ?title ?format ?file {{ VALUES ?act {{ {named} }} ?act jolux:isRealizedBy ?text . ?text jolux:language <{LANGUAGE}{language}> .
            OPTIONAL {{ ?text jolux:title ?title }} OPTIONAL {{ ?text jolux:isEmbodiedBy ?m . ?m jolux:userFormat ?format ; jolux:isExemplifiedBy ?file }} }}""")
        found: dict[str, tuple[str, dict[str, str]]] = {}
        for r in rows:
            _, files = found.setdefault(r["act"], (plain_title(r.get("title", "")), {}))
            if r.get("file"):
                files[r["format"].rpartition("/")[2]] = self.address(r["file"])
        return found

    def address(self, file: str) -> str:
        return file.replace(self.data + "filestore/", self.web + "filestore/", 1)

    def text(self, url: str) -> Text:
        if not url.startswith(self.web):
            die(f"{self.name} names a file outside its own site: {url}", EXIT_UPSTREAM, tool="law")
        status, body, headers, _ = self.get(url)
        try:
            root = etree.fromstring(body, _XML) if status == 200 else None
        except etree.XMLSyntaxError:
            root = None
        if root is None or etree.QName(root).localname != "akomaNtoso":
            die(f"{self.name} gave no text for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool="law")
        return Text(root, url, headers[RETRIEVED_AT], body)


# ---------------- a text ----------------

_BLOCKS = {"p", "listIntroduction", "listWrapUp", "heading", "subheading", "tr", "block", "docTitle"}
_SKIPPED = {"", "meta", "authorialNote", "noteRef", "note"}
_IMAGE = "[IMAGE: see the official page]"


def _name(node: Any) -> str:
    return etree.QName(node).localname if isinstance(node.tag, str) else ""


def _id(node: Any) -> str:
    return node.get("eId") or node.get("id") or ""


def words(node: Any) -> str:
    """The words of an element, without the notes of the editors."""
    def inner(e: Any) -> str:
        out = [e.text or ""]
        for child in e:
            name = _name(child)
            if name in ("img", "foreign", "math"):
                out.append(f" {_IMAGE} ")
            elif name in ("br", "p", "item", "num"):
                out.append(f" {inner(child)} ")
            elif name not in _SKIPPED and not (name == "placeholder" and "TAB" in "".join(child.attrib.values())):
                out.append(inner(child))
            out.append(child.tail or "")
        return "".join(out)

    return " ".join(re.sub("[\u00ad\u200b\ufeff]", "", inner(node)).split())


def lines(node: Any, number: list[str] | None = None) -> list[str]:
    """The text line by line, each with its number in front: "2 Der Urlaub ...", "e. 1. zu einem Teil ..."."""
    number = [] if number is None else number
    out: list[str] = []
    for child in node:
        name = _name(child)
        if name in _SKIPPED:
            continue
        if name == "num":
            number += filter(None, [words(child)])
        elif name == "tr":
            out.append(" | ".join(" ".join(lines(cell)) for cell in child if _name(cell)))
        elif name in ("img", "foreign", "math"):
            out.append(_IMAGE)
        elif name in _BLOCKS and not any(_name(n) in _BLOCKS for n in child.iterdescendants() if not any(_name(a) in _SKIPPED for a in (n, *n.iterancestors()))):
            if said := words(child):
                out.append(" ".join([*number, said]))
                number.clear()
        else:
            held = len(number)
            if (child.text or "").strip() and name not in _BLOCKS:
                number.append(" ".join(child.text.split()))
            out += lines(child, number)
            if name in ("item", "paragraph", "level") and len(number) > held:  # a number without words: "c. (aufgehoben)" in one piece
                out.append(" ".join(number))
                number.clear()
        if (child.tail or "").strip() and name not in _BLOCKS | {"num"}:
            out.append(" ".join(child.tail.split()))
    return [line for line in out if line.strip(" |")]


@dataclass(frozen=True)
class Note:
    place: str  # the number of the paragraph it stands at, "" for the whole provision
    text: str
    refs: tuple[tuple[str, str], ...]  # (what is said since the reference before, address)


def _note(place: str, node: Any) -> Note:
    refs: list[tuple[str, str]] = []
    said = ""

    def scan(e: Any) -> None:
        nonlocal said
        if _name(e) == "ref":
            refs.append((" ".join(said.split()), e.get("href", "")))
            said = ""
        else:
            said += e.text or ""
            for child in e:
                scan(child)
        said += (e.tail or "") if e is not node else ""

    scan(node)
    return Note(place, " ".join("".join(node.itertext()).split()), tuple(refs))


@dataclass(frozen=True)
class Unit:
    """A provision, or a part of an act that has no numbered ones."""

    id: str
    label: str  # Art. 329g, or what the part is called
    title: str
    node: Any = field(compare=False, repr=False)
    part: Any = field(default=None, compare=False, repr=False)  # the final part of the act, or the annex, it stands in

    @cached_property
    def lines(self) -> list[str]:
        found: list[str] = []
        number: list[str] = []
        for child in self.node:
            if _name(child) in ("num", "heading") or _name(child) in _SKIPPED:
                continue
            holder = etree.Element("part")
            holder.append(_copy(child))
            found += lines(holder, number)
        return found + ([" ".join(number)] if number else [])

    @cached_property
    def notes(self) -> list[Note]:
        out = []
        for n in self.node.iter("{*}authorialNote"):
            at = next((a for a in n.iterancestors("{*}paragraph") if self.node in a.iterancestors()), None)
            place = words(at.find("{*}num")) if at is not None and at.find("{*}num") is not None else ""
            out.append(_note(place, n))
        return list(dict.fromkeys(out))

    @cached_property
    def notes_above(self) -> list[Note]:
        """The notes at the headings it stands under. When a whole title is new, only that heading says so."""
        heads = [h for a in self.node.iterancestors() for h in a.iterchildren("{*}num", "{*}heading")]
        return list(dict.fromkeys(_note("above", n) for h in heads for n in h.iter("{*}authorialNote")))

    @property
    def headings(self) -> list[str]:
        """Its own title and those of the parts it stands in, nearest first."""
        return [words(h) for a in (self.node, *self.node.iterancestors()) for h in a.iterchildren("{*}heading")]

    @property
    def key(self) -> str:
        """The same in every version. The ids of the final parts are only counted, so those go by their title."""
        return re.sub(r"\W+", "", f"{words(self.part.find('{*}heading'))} {self.label}").lower() if self.part is not None and self.part.find("{*}heading") is not None else self.id


def _copy(node: Any) -> Any:
    """An element of its own, so that lines() may read it without its neighbours. The tail is text of the parent and stays."""
    return etree.fromstring(etree.tostring(node, with_tail=False), _XML)


def article_key(text: str) -> str:
    """art_329_g_bis and "329g bis" are the same article: 329gbis."""
    return re.sub(r"[\W_]+", "", text.lower().replace("art_", " ").rpartition("/")[2])


@dataclass(frozen=True)
class Text:
    root: Any = field(compare=False, repr=False)
    url: str
    retrieved: str
    body: bytes = field(compare=False, repr=False)

    @cached_property
    def units(self) -> list[Unit]:
        """The whole act: each article, and each part that has none, such as an annex."""
        out: list[Unit] = []
        used: set[str] = set()

        def add(node: Any, part: Any) -> None:
            base = re.sub(r"\s+", "_", _id(node)) or (_id(part) if part is not None else "") or _name(node).lower()
            name, n = base, 1
            while name in used:
                n += 1
                name = f"{base}~{n}"
            used.add(name)
            num, head = node.find("{*}num"), node.find("{*}heading")
            label = words(num) if num is not None else ""
            title = words(head) if head is not None else ""
            if _name(node) == "article":
                title = title or " / ".join(reversed([words(a.find("{*}heading")) for a in node.iterancestors("{*}level") if a.find("{*}heading") is not None]))
            if part is not None and part is not node:
                above = part_title(part)
                label = f"{above}, {label}" if label and above else above or label
            unit = Unit(name, label or title or part_title(node) or name, title if label else "", node, part)
            if _name(node) == "article" or unit.lines:
                out.append(unit)

        def walk(node: Any, part: Any) -> None:
            name = _name(node)
            if name in _SKIPPED | {"num", "heading", "preface", "signature"}:
                return
            if name in ("transitional", "proviso", "component"):
                part = node
            if name == "article" or node.find(".//{*}article") is None:
                add(node, part)
                return
            for child in node:
                walk(child, part)

        for top in self.root.iter("{*}act", "{*}doc"):
            if top.getparent() is self.root:
                for child in top:
                    if _name(child) in ("preamble", "body", "attachments"):
                        for each in [child] if _name(child) == "preamble" else child:
                            walk(each, None)
                    elif _name(child) == "components":
                        for each in child:
                            walk(each, None)
        return out


def part_title(part: Any) -> str:
    """What a final part or an annex is called."""
    if (head := part.find("{*}heading")) is not None:
        return words(head)
    blocks = [words(b) for b in part.iter("{*}block", "{*}container") if _name(b) == "block"]
    return " ".join(filter(None, blocks))
