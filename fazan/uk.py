"""UK law from legislation.gov.uk (Open Government Licence): `fazan law uk search|text|applicable`.

The site gives each provision as it stood on a day, with the nations it applies in, the notes of its editors and the
changes they have not worked in yet. It keeps printing a provision that was repealed for some cases only.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import re
from typing import Any, Iterable
from urllib.parse import quote

from lxml import etree

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, UK_NOTE, heading

TOOL = "law"
SITE = "https://www.legislation.gov.uk/"
_KINDS = {"s": "section", "ss": "section", "sec": "section", "art": "article", "reg": "regulation", "r": "rule", "sch": "schedule", "para": "paragraph", "pt": "part"}
_SECONDARY = ("uksi", "ssi", "wsi", "nisr", "nisi", "nisro", "uksro", "ukmo", "ukci")
_NATIONS = {"E": "England", "W": "Wales", "S": "Scotland", "N.I.": "Northern Ireland"}
_NOT_WORDS = {"CommentaryRef", "FootnoteRef", "MarginNoteRef", "Commentaries", "Footnotes", "Metadata"}
_TEXTUAL = re.compile(r"insert|substitut|omit|repeal|revoke|word|add|renumber|amend|replace", re.I)
_NOTE_DATE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b")
_SOME_CASES = re.compile(r"for (?:specified|certain|the) purposes|for specified cases|in so far as (?!not already)|\bpartly\b", re.I)
# Effects that change no words of the act: rules on older cases, and changes made in the act that amended it.
_SAVES = re.compile(r"\s*(?:savings?|transitional)\b", re.I)
_OF_ANOTHER = re.compile(r"\bearlier (?:affecting|commencing)\b", re.I)
EU_LEFT = "20210101"
SOME_CASES = "[REPEALED FOR SOME CASES on this date. The words below hold only for the others, see the notes and the rules]"
MAX_RULES = 12  # provisions fetched for the rules of one comparison


# ---------------- names and addresses ----------------


def split_reference(text: str) -> tuple[str, str] | None:
    """(act, provision path or "") of an address or a number such as ukpga/1988/50/section/21/2026-04-30."""
    found = recognise(text)
    if found is None or found.source != "uk":
        return None
    return found.id, _provision_path(found.provision.strip("/").split("/")) if found.provision else ""


def _provision_path(parts: Iterable[str]) -> str:
    """The section, article or paragraph a path leads to, without its subsections."""
    parts = list(parts)
    if parts[:1] == ["schedule"]:
        named = re.match(r"schedule(?:/(?!part/|paragraph/)\w+)?(?:/part/\w+)?(?:/paragraph/\w+)?", "/".join(parts))
        return named[0] if named else ""
    return "/".join(parts[:2])


def paths(act: str, article: str) -> list[str]:
    """Where a provision named the way people write it can be: "21", "s. 21(1)", "reg 29", "Schedule 2 paragraph 1"."""
    if "/" in article:
        return [_provision_path(article.strip("/").split("/"))]
    words = re.findall(r"[a-z]+(?=[.\s\d])|\d+[a-z]*", re.sub(r"\([^)]*\)", "", article.lower()) + " ")
    if len(words) == 1 and words[0][0].isdigit():
        kinds = ("article",) if act.startswith("eu") else ("regulation", "article", "rule") if act.split("/")[0] in _SECONDARY else ("section",)
        return [f"{kind}/{words[0].upper()}" for kind in kinds]
    named = "/".join(_KINDS.get(w, w) if w in _KINDS or w in _KINDS.values() else w.upper() for w in words)
    if not re.fullmatch(r"(?:section|article|regulation|rule)/\w+|schedule(?:/\d\w*)?(?:/part/\w+)?(?:/paragraph/\w+)?", named):
        die(f"{article!r} is not a provision: write 21, \"regulation 29\" or \"schedule 2 paragraph 1\"", EXIT_USAGE, tool=TOOL)
    return [named]


def _label(path: str) -> str:
    return path[:1].upper() + path[1:].replace("/", " ")


def _extent(node: Any) -> str:
    """The nations a provision applies in, "" when it is all of the UK or not told."""
    told = next((n.get("RestrictExtent") for n in (node, *node.iterancestors()) if n.get("RestrictExtent")), "")
    nations = [_NATIONS[part] for part in told.split("+") if part in _NATIONS]
    return "" if len(nations) in (0, 4) else " and ".join(filter(None, [", ".join(nations[:-1]), nations[-1]]))


# ---------------- one document ----------------


@dataclass(frozen=True)
class Page:
    root: Any
    url: str
    retrieved: str
    body: bytes

    @property
    def act(self) -> str:
        return self.root.get("IdURI", "").partition("/id/")[2]

    @property
    def title(self) -> str:
        return " ".join((self.root.findtext(".//{http://purl.org/dc/elements/1.1/}title") or self.act).split())

    @property
    def born(self) -> str:
        """The day the act was passed or made."""
        return next((e.get("Date").replace("-", "") for e in self.root.iter("{*}EnactmentDate", "{*}Made") if e.get("Date")), "")

    @property
    def unrevised(self) -> bool:
        return any(e.get("Value") == "final" for e in self.root.iter("{*}DocumentStatus"))

    @property
    def starts(self) -> str:
        """The day an instrument the site does not revise came into force."""
        return min((e.get("Date").replace("-", "") for c in self.root.iter("{*}ComingIntoForce") for e in c.iter("{*}DateTime") if e.get("Date")), default="")

    @property
    def versions(self) -> list[str]:
        links = (e.get("title", "") for e in self.root.iter("{http://www.w3.org/2005/Atom}link") if e.get("rel", "").endswith("hasVersion"))
        return sorted({t[:10].replace("-", "") for t in links if re.match(r"\d{4}-\d\d-\d\d", t)})


def _fetch(act: str, path: str = "", day: str = "") -> Page | None:
    """A provision, or a whole act, as it stood on a day; without a day the newest text. None: the site has none."""
    url = SITE + "/".join(filter(None, [quote(act, safe="/-"), quote(path, safe="/"), _law._iso_date(day) if day else "", "data.xml"]))
    status, body, headers, final_url = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    if status in (400, 404, 410):  # 400: no act has this number
        return None
    try:
        root = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)) if status == 200 else None
    except etree.XMLSyntaxError:
        root = None
    if root is None or etree.QName(root).localname != "Legislation":
        die(f"legislation.gov.uk gave no text for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return Page(root, final_url.removesuffix("/data.xml").replace("http://", "https://"), headers[RETRIEVED_AT], body)


def _name(node: Any) -> str:
    return etree.QName(node).localname if isinstance(node.tag, str) else ""


def _inline(node: Any, whole: bool) -> str:
    """The words of an element without the marks of notes. whole: all of the provision is marked as repealed, so not each part again."""
    out = [node.text or ""]
    for child in node:
        name = _name(child)
        if name in ("Image", "Figure"):
            out.append("[IMAGE: see the page]")
        elif name and name not in _NOT_WORDS:
            words = _inline(child, whole)
            out.append(f"[repealed for some cases: {words}]" if name == "Repeal" and words.strip() and not whole else words)
        out.append(child.tail or "")
    return "".join(out)


_LINE = {"Text", "Title", "Subtitle", "Number", "Para", "ListItem", "P"}


def _lines(node: Any, whole: bool, number: list[str] | None = None) -> list[str]:
    """The text of a provision line by line, each with its number: "(1)(a) that the tenancy has come to an end"."""
    top, number = number is None, [] if number is None else number
    out: list[str] = []
    for child in node:
        name = _name(child)
        if not name or name in _NOT_WORDS:
            continue
        if name == "Pnumber":
            told = " ".join(_inline(child, True).split())
            if told and not (top and _name(node) == "P1"):
                number.append(f"{told.strip('().')}. " if _name(node) == "P1" else f"({told.strip('().')})")
        elif name == "tr":
            out.append(" | ".join(" ".join(_inline(cell, whole).split()) for cell in child))
        elif name in ("Image", "Figure"):
            out.append("[IMAGE: see the page]")
        elif name in _LINE and not any(_name(n) in _LINE | {"P2", "P3", "tr"} for n in child.iterdescendants()):
            if words := " ".join(_inline(child, whole).split()):
                out.append(" ".join(filter(None, ["".join(number).strip(), words])))
                number.clear()
        else:
            out += _lines(child, whole, number)
    return out


def _repealed_share(node: Any) -> float:
    """How much of the text is marked as repealed, although it is still printed."""
    total = gone = 0
    for text in node.xpath(".//text()[normalize-space()]"):
        holder = text.getparent()
        inside = [holder, *holder.iterancestors()]
        if any(_name(n) in _NOT_WORDS for n in inside):
            continue
        total += len(text.strip())
        gone += len(text.strip()) if any(_name(n) == "Repeal" for n in inside if n is not node) else 0
    return gone / total if total else 0.0


@dataclass(frozen=True)
class Note:
    kind: str  # F: the words were changed, C: they apply with changes elsewhere, I: they came into force, E: where they apply
    text: str
    refs: tuple[tuple[str, str, bool], ...]  # (address, address the range runs up to or "", whether it is named as a saving)

    @property
    def date(self) -> str:
        return max((f"{y}{int(m):02d}{int(d):02d}" for d, m, y in _NOTE_DATE.findall(self.text)), default="")


def _scan(e: Any, before: str, refs: list[tuple[str, str, bool]]) -> str:
    """The words up to the end of this element. Collects its references: those in brackets that begin with "with" are savings."""
    if _name(e) in ("Citation", "CitationSubRef") and e.get("URI"):
        saving = re.search(r"\((?:with|subject to)\b[^()]*(?:\([^()]*\)[^()]*)*$", " ".join(before.split()))
        refs.append((e.get("URI").partition("/id/")[2], (e.get("UpTo") or "").partition("/id/")[2], bool(saving)))
    before += e.text or ""
    for child in e:
        before = _scan(child, before, refs) + (child.tail or "")
    return before


def _notes(root: Any, node: Any) -> list[Note]:
    """The editors' notes on a provision and on the parts of the act it stands in."""
    asked = [e.get("Ref") or e.get("CommentaryRef") for e in node.iter() if isinstance(e.tag, str) and (e.get("CommentaryRef") or _name(e) == "CommentaryRef")]
    for above in node.iterancestors():
        for head in above.iterchildren("{*}Number", "{*}Title"):
            asked += [e.get("Ref") or e.get("CommentaryRef") for e in head.iter() if isinstance(e.tag, str) and (e.get("CommentaryRef") or _name(e) == "CommentaryRef")]
    held = {c.get("id"): c for c in root.iter("{*}Commentary")}
    out = []
    for ref in dict.fromkeys(asked):
        if (c := held.get(ref)) is None:
            continue
        refs: list[tuple[str, str, bool]] = []
        _scan(c, "", refs)
        out.append(Note(c.get("Type", ""), " ".join("".join(c.itertext()).split()), tuple(refs)))
    return out


def _nodes(root: Any, path: str) -> list[Any]:
    """The provision in the document: several when the nations have different texts of it."""
    wanted = path.replace("/", "-").lower()
    return [n for n in root.iter("{*}P1", "{*}Schedule", "{*}Part") if (n.get("id") or "").lower() == wanted]


def _provisions(root: Any) -> list[Any]:
    """All of an act: each numbered provision, and each part that has none, such as a table or a treaty in a schedule."""
    def parts(node: Any) -> list[Any]:
        if _name(node) in _NOT_WORDS | {"", "Title", "Number", "TitleBlock", "Reference", "Contents", "SignedSection"}:
            return []
        if _name(node) == "P1" or not any(n.get("id") for n in node.iterdescendants("{*}P1")):
            return [node] if _lines(node, True) else []
        return [part for child in node for part in parts(child)]

    return [part for top in root.iter("{*}Body", "{*}EUBody", "{*}Schedules") for child in top for part in parts(child)]


# ---------------- a wording on a day ----------------


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force or not_published
    begins: str
    printed: str  # headings and lines as they are saved
    plain: str  # to compare two dates
    notes: tuple[Note, ...] = ()
    some_cases: tuple[str, ...] = ()  # notes that say it holds, or was repealed, for some cases only
    page: Page | None = None
    nations: str = ""


def _group(node: Any) -> Any:
    above = node.getparent()
    return above if above is not None and _name(above) == "P1group" and sum(_name(n) == "P1" for n in above) == 1 else node


def _dated(node: Any, name: str) -> str:
    return next((n.get(name).replace("-", "") for n in (node, *node.iterancestors()) if n.get(name)), "")


def _heading(node: Any) -> str:
    """The heading a part of a schedule stands under: "Article 2 Right to life"."""
    for above in (node, *node.iterancestors("{*}Chapter", "{*}Part", "{*}Schedule")):
        if words := " ".join(" ".join(_inline(t, True) for t in above.iter("{*}Number", "{*}Title") if t.getparent() is above or _name(t.getparent()) == "TitleBlock" and t.getparent().getparent() is above).split()):
            return words
    return ""


def _read(page: Page, node: Any, day: str) -> Wording:
    group = _group(node)
    begins, whole = _dated(group, "RestrictStartDate"), _repealed_share(node) > 0.95
    if page.unrevised:
        begins = page.starts or page.born
    status = next((n.get("Status") for n in (node, *node.iterancestors()) if n.get("Status")), "")
    lines, notes, nations = _lines(node, whole), tuple(_notes(page.root, node)), _extent(group)
    if status in ("Repealed", "Dead") or lines and not re.search(r"\w", " ".join(lines)):
        state = "not_in_force"
    elif begins > day or status == "Prospective" and not begins:
        state = "not_yet_in_force"
    else:
        state = "in_force"
    marks = {"in_force": f"in force since {begins}", "not_in_force": f"NOT IN FORCE on this date: repealed{f' from {begins}' if begins else ''}", "not_yet_in_force": f"NOT YET IN FORCE on this date{f': starts {begins}' if begins else ''}"}[state]
    title = next((" ".join(_inline(t, True).split()) for t in group.iterchildren("{*}Title")), "") if group is not node else _heading(node)
    pid = next((n.get("id") for n in (node, *node.iterancestors()) if n.get("id")), _name(node).lower())
    label = _label(pid.replace("-", "/"))
    partial = [n.text for n in notes if state == "in_force" and (n.kind == "I" and _SOME_CASES.search(n.text) and not _later_in_full(notes, n) or n.kind == "F" and _is_repeal_shown(node, page.root, n))]
    if state == "not_in_force":
        lines = ["[no words on this date]"]
    elif whole:  # the mark must be in the text: the words are the same as before the repeal
        lines = [SOME_CASES, *lines]
    head = heading(f"{pid} — {label}{f': {title}' if title else ''}", filter(None, [marks, f"applies in {nations} only" if nations else "", "as first made, without later changes" if page.unrevised else ""]))
    told = [f"{UK_NOTE}{n.kind}: {n.text}" for n in notes]
    plain = "\n".join([state, nations, *lines])
    return Wording(state, begins, "\n".join([head, *lines, "", *told]).rstrip(), plain, notes, tuple(partial), page, nations)


def _later_in_full(notes: tuple[Note, ...], partial: Note) -> bool:
    """Whether a later note says that the rest came into force too."""
    return any(n.kind == "I" and n.date >= partial.date and re.search(r"in ?so ?far as not already in force|wholly in force", n.text, re.I) for n in notes)


def _is_repeal_shown(node: Any, root: Any, note: Note) -> bool:
    shown = {e.get("CommentaryRef") for e in node.iter("{*}Repeal") if re.search(r"\w", "".join(e.itertext()))}
    return any(" ".join("".join(c.itertext()).split()) == note.text for c in root.iter("{*}Commentary") if c.get("id") in shown)


def wording(act: str, path: str, day: str, known: Iterable[Page] = ()) -> list[Wording] | None:
    """The provision as it stood on a day, one for each text the nations have. None: the act has no such provision."""
    for page in known:  # a wording that already stood then, and that nothing had replaced
        nodes = _nodes(page.root, path)
        if nodes and all("" < _dated(_group(n), "RestrictStartDate") <= day and not "" < _dated(_group(n), "RestrictEndDate") <= day for n in nodes):
            return [_read(page, n, day) for n in nodes]
    page = _fetch(act, path, day)
    if page is None:
        page = _fetch(act, path)
        if page is None or not _nodes(page.root, path):
            return None
        if not page.unrevised or page.born > day:
            state = "not_published" if day < page.born else "not_in_force" if any(v <= day for v in page.versions) else "not_yet_in_force"
            mark = "NOT IN FORCE" if state == "not_in_force" else "NOT YET IN FORCE"
            pid = path.replace("/", "-")
            why = "the act was not passed yet" if state == "not_published" else "legislation.gov.uk has no such provision in force on it"
            return [Wording(state, "", heading(f"{pid} — {_label(path)}", [f"{mark} on this date: {why}"]) + "\n[no words on this date]", state, page=page)]
    nodes = _nodes(page.root, path)
    if not nodes:
        die(f"legislation.gov.uk sent a page for {act} without {_label(path)}; open {page.url}", EXIT_UPSTREAM, tool=TOOL)
    return [_read(page, n, day) for n in nodes]


# ---------------- changes the site has not worked in ----------------


def _pending(page: Page, path: str, day: str) -> tuple[list[str], list[str]]:
    """(changes in force by the day that the text does not hold, or that may be, other things said of the provision or the act)."""
    pid = path.replace("/", "-").lower()
    above = {(a.get("id") or "").lower() for n in _nodes(page.root, path) for a in n.iterancestors()} - {""}
    missing, other = [], []
    for effect in page.root.iter("{*}UnappliedEffect"):
        if effect.get("RequiresApplied") == "false" or "(repealed)" in "".join(t.text or "" for t in effect.iterchildren("{*}AffectingTitle")) or re.search(r"no further action required", effect.get("Comments", ""), re.I):
            continue
        refs = [(e.get(k) or "").lower() for part in effect.iterchildren("{*}AffectedProvisions") for e in part.iter() for k in ("Ref", "FoundRef") if e.get(k)]
        spans = [((e.get("Start") or "").lower(), (e.get("End") or "").lower()) for part in effect.iterchildren("{*}AffectedProvisions") for e in part.iter() if e.get("Start")]
        # "Sch. 10 para. 6" names the schedule too. That is not every paragraph of it, when all it names inside is another one.
        inside = [x for x in (*refs, *(end for span in spans for end in span)) if x not in above]
        elsewhere = bool(inside) and all(_other_paragraph(pid, x) for x in inside) and all(_between(a, a, b) or not _other_paragraph(a, b) for a, b in spans)
        mine = not path or any(r == pid or r.startswith(pid + "-") or r in above and not elsewhere for r in refs) or any(_between(pid, a, b) for a, b in spans)
        general = not refs and not spans  # "Act", "Blanket amendment"
        if not (mine or general):
            continue
        dates = sorted(e.get("Date").replace("-", "") for e in effect.iter("{*}InForce") if e.get("Date"))
        title = " ".join(next((t.text or "" for t in effect.iterchildren("{*}AffectingTitle")), "").split())
        kind = effect.get("Type", "")
        undated = not dates and not any(e.get("Prospective") == "true" for e in effect.iter("{*}InForce"))
        told = f"{title} ({effect.get('AffectingURI', '').partition('/id/')[2]}), {effect.get('AffectingProvisions', '')}: {effect.get('AffectedProvisions', '')} {effect.get('Type', '')}"
        words = _TEXTUAL.search(kind) and not _SAVES.match(kind) and (mine or not _OF_ANOTHER.search(kind))
        if words and (undated or dates and dates[0] <= day):
            missing.append(told + (f", in force {_law._iso_date(dates[0])}" if dates else ", and the site does not say from which day") + ("" if mine else ". It does not name the provisions it changes"))
        elif mine or dates and dates[0] <= day:
            other.append(told + (f", from {_law._iso_date(dates[0])}" if dates else ", no date yet"))
    return list(dict.fromkeys(missing)), list(dict.fromkeys(other))


def _other_paragraph(pid: str, ref: str) -> bool:
    """Whether both are paragraphs of one schedule, and not the same one."""
    here, there = (re.match(r"(schedule(?:-\w+)?-paragraph)-(\w+)", x) for x in (pid, ref))
    return bool(here and there and here[1] == there[1] and here[2] != there[2])


def _between(pid: str, start: str, end: str) -> bool:
    cut = lambda ref: re.fullmatch(r"(.*?)-(\d+)(\w*)", ref)  # noqa: E731
    here, first, last = cut(pid), cut(start), cut(end)
    return bool(here and first and last and here[1] == first[1] == last[1] and (int(first[2]), first[3]) <= (int(here[2]), here[3]) <= (int(last[2]), last[3]))


# ---------------- commands ----------------


def find_laws(query: str) -> list[dict[str, str]]:
    """Laws by the words of their title, acts first."""
    status, body, _, _ = cached_get(f"{SITE}all/data.feed", params={"title": query, "results-count": 100}, timeout=60.0, ttl_s=1800, min_interval_s=1.0, tool=TOOL)
    if status != 200:
        die(f"legislation.gov.uk search answered HTTP {status}; try again later", EXIT_UPSTREAM, tool=TOOL)
    rows = []
    for e in etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True)).iter("{*}entry"):
        act = (e.findtext("{*}id") or "").partition("/id/")[2]
        title = " ".join("".join(e.find("{*}title").itertext()).split())
        if act:
            rows.append({"id": act, "title": title, "citation_url": SITE + act})
    plain = lambda s: re.sub(r"\W+", " ", s.lower()).removeprefix("the ").strip()  # noqa: E731
    return sorted(rows, key=lambda r: (plain(r["title"]) != plain(query), r["id"].split("/")[0] in _SECONDARY, bool(re.search(r"\b(?:amendment|commencement|consequential|revocation)\b", r["title"], re.I)), len(r["title"])))


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"No UK law has {a.query!r} in its title", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def _request(a: argparse.Namespace) -> tuple[str, str]:
    found = split_reference(a.id)
    if not found:
        die(f"{a.id!r} is not a UK law: write its number, such as ukpga/2015/15, or its address on legislation.gov.uk. Find it with `fazan search --uk WORDS`", EXIT_USAGE, tool=TOOL)
    return found


def _provision_of(act: str, path: str, article: str | None, day: str) -> tuple[str, list[Wording]]:
    tried = [path] if path else paths(act, article or "")
    for one in tried:
        if (found := wording(act, one, day)) is not None:
            return one, found
    die(f"{act} has no {' or '.join(_label(p) for p in tried)} on legislation.gov.uk: look at {SITE}{act}/contents", EXIT_NOT_FOUND, tool=TOOL)


def cmd_text(a: argparse.Namespace) -> None:
    act, path = _request(a)
    dated = re.search(r"/(\d{4}-\d\d-\d\d)(?:/|$)", a.id)  # the date in an address counts
    day = _law.day_asked(a.as_of or (dated[1] if dated else None))
    if path or a.article:
        path, found = _provision_of(act, path, a.article, day)
        page = found[0].page
    else:
        page = _fetch(act, "", day) or _fetch(act)
        if page is None or page.born > day:
            die(f"legislation.gov.uk has no {act}" + (f" on {_law._iso_date(day)}" if page else ""), EXIT_NOT_FOUND, tool=TOOL)
        found = [_read(page, n, day) for n in _provisions(page.root)]
        if not found:
            die(f"legislation.gov.uk has no readable text of {act}, perhaps only a PDF: look at {page.url}", EXIT_NOT_FOUND, tool=TOOL)
    missing, other = _pending(page, path, day)
    gaps = [f"holds for some cases only: {note}" for w in found for note in w.some_cases]
    state = found[0].state if path else "in_force" if any(w.state == "in_force" for w in found) else "not_in_force"
    for told in (*(f"NOT IN THIS TEXT: {m}" for m in missing), *gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {page.act}: {told}", tool=TOOL)
    head = [f"# {page.title}{f', {_label(path)}' if path else ''}", "", f"- **Act:** `{page.act}`", f"- **Citation URL:** {page.url}", f"- **Text of:** {_law._iso_date(day)}", f"- **Source:** {_law.CREDITS['uk']}"]
    head += [f"- **WARNING, not in this text:** {m}" for m in missing] + [f"- **WARNING:** {g}" for g in gaps] + [f"- **Also said of it:** {o}" for o in other]
    write_artifact(
        a.out,
        safe_filename(f"{page.act}{f'_{path}' if path else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(w.printed for w in found)]) + "\n",
        kind="law",
        source_url=page.url,
        retrieved_at=page.retrieved,
        source_bytes=page.body,
        citation_url=page.url,
        version_or_as_of=day,
        extra={"id": page.act, "jurisdiction": "uk", "official": True, "article": _label(path) if path else None, "act_status": "not_yet_in_force" if state == "not_published" else state, "gaps": gaps, "unmerged_changes": missing},
    )


def _rule_places(notes: Iterable[Note], first: str) -> list[tuple[str, str, str]]:
    """(act, provision, provision the range runs up to) of each saving and start that the notes on recent changes name, savings first."""
    recent = str(int(first) - applicable.RECENT)
    out: list[tuple[int, tuple[str, str, str]]] = []
    for note in sorted((n for n in notes if n.kind in ("F", "I") and n.date > recent), key=lambda n: n.date, reverse=True):
        by_order = any(uri.split("/")[0] in _SECONDARY for uri, _, _ in note.refs)
        for uri, upto, saving in note.refs:
            found, end = split_reference(uri), split_reference(upto) if upto else None
            if found and found[1] and (saving or by_order and found[0].split("/")[0] in _SECONDARY):
                out.append((0 if saving else 1, (*found, end[1] if end else "")))
    return list(dict.fromkeys(place for _, place in sorted(out, key=lambda o: o[0])))


def contents(act: str) -> list[tuple[str, str]]:
    """(what --article takes, title) of every provision that the contents of an act name."""
    found = split_reference(act)
    page = _fetch(found[0], "contents") if found else None
    out: dict[str, str] = {}
    for item in [] if page is None else page.root.iter("{*}ContentsItem", "{*}ContentsSchedule"):
        named = split_reference(item.get("IdURI", "").partition("/id/")[2])
        title = item.find("{*}ContentsTitle")
        if named and re.match(r"(?:section|article|regulation|rule|schedule)\b", named[1]):
            out.setdefault(named[1].replace("/", " "), "" if title is None else " ".join("".join(title.itertext()).split()))
    return list(out.items())


def _own_rules(act: str) -> list[tuple[str, str, str]]:
    """The provisions of an act on its own start: an instrument says there to which contracts or cases it applies."""
    page = _fetch(act, "contents")
    items = [] if page is None else [e.getparent() for e in page.root.iter("{*}ContentsTitle") if re.search(r"commencement|transition|savings?\b(?! for)", "".join(e.itertext()), re.I)]
    found = [split_reference(e.get("IdURI", "").partition("/id/")[2]) for e in items]
    return [(*f, "") for f in found if f and re.match(r"(?:section|article|regulation|rule|schedule)\b", f[1])][:4]


def _rules(places: list[tuple[str, str, str]]) -> tuple[list[tuple[str, str]], dict[str, list[str]], dict[str, bool]]:
    """([(act, its title)], act -> its rules as they are saved, what could not be read)."""
    titles: dict[str, str] = {}
    texts: dict[str, list[str]] = {}
    gaps: dict[str, bool] = {}
    whole: dict[tuple[str, str], int] = {}  # of a schedule with several paragraphs named, one page is enough
    for act, path, end in places:
        if "/paragraph/" in path:
            holder = path.partition("/paragraph/")[0]
            whole[act, holder] = whole.get((act, holder), 0) + 1 + bool(end)
    pages: dict[tuple[str, str], Page | None] = {}
    for act, path, end in places:
        holder = path.partition("/paragraph/")[0]
        key = (act, holder) if whole.get((act, holder), 0) > 1 else (act, path)
        if key not in pages:
            if len(pages) == MAX_RULES:
                left = [f"{x} {_label(y)}" for x, y, _ in places[places.index((act, path, end)) :]]
                gaps[f"these provisions, which the notes name beside a change, were not read: {'; '.join(left)}"] = False
                break
            pages[key] = _fetch(*key)
        page = pages[key]
        nodes = [] if page is None else _nodes(page.root, path) if not end else [n for n in page.root.iter("{*}P1") if _between((n.get("id") or "").lower(), path.replace("/", "-"), end.replace("/", "-"))]
        if page is None or not nodes:
            gaps[f"{act} {_label(path)}, which the notes name beside a change, could not be read: open {SITE}{act}/{path}"] = True
            continue
        titles[act] = page.title
        for n in nodes:
            text = _read(page, n, _law._today8()).printed
            if text not in texts.setdefault(act, []):
                texts[act].append(text)
    return list(titles.items()), texts, gaps


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    act, path = _request(a)
    if not path and not a.article:
        die(f"which provision? For example `fazan compare {act} 21` or `fazan compare {act} \"schedule 2 paragraph 1\"`", EXIT_USAGE, tool=TOOL)
    path, now = _provision_of(act, path, a.article, days["today"])
    act = now[0].page.act
    found: dict[str, list[Wording]] = {days["today"]: now}
    for day in sorted(set(days.values()) - {days["today"]}, reverse=True):
        found[day] = wording(act, path, day, [w[0].page for w in found.values()]) or die(f"legislation.gov.uk stopped giving {act}", EXIT_UPSTREAM, tool=TOOL)
    first = min(days.values())
    gaps: dict[str, bool] = {}
    notes, body, names = [], [], {day: ", ".join(n for n, d in days.items() if d == day) for day in found}
    by_words: dict[str, list[str]] = {}
    for day in sorted(found):
        by_words.setdefault("\n\n".join(w.printed for w in found[day]), []).append(day)
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name in names[day].split(", ")), "", words, ""]
    for day, wordings in sorted(found.items()):
        for note in (note for w in wordings for note in w.some_cases):
            gaps[f"these words hold for some cases only, or were repealed for some: {note}. Say which case is yours"] = False
        if wordings[0].page and wordings[0].page.root.find(".//{*}Versions") is not None or len(wordings) > 1:
            gaps[f"on {_law._iso_date(day)} legislation.gov.uk has different texts for parts of the UK: say which one is yours"] = False
    page = now[0].page
    missing, other = _pending(page, path, max(days.values()))
    # Such a text is not the law of the last date, however equal the words are: True, which makes the comparison incomplete.
    gaps |= {f"legislation.gov.uk has not worked this change into its text yet: {m}. The words printed are not the law from then on: read the change itself": True for m in missing}
    if page.unrevised:
        notes.append("legislation.gov.uk keeps this instrument as it was first made and does not add later changes" + ("" if missing else "; it lists none that is still missing"))
    notes += [f"also said of this provision or act: {o}" for o in other[:5]] + ([f"and {len(other) - 5} more such changes, listed on the page"] if len(other) > 5 else [])
    if act.startswith("eu") and first < EU_LEFT:
        gaps["until 31 December 2020 this was EU law, and legislation.gov.uk does not say from which day it applied: for dates before 2021 compare the EU act too (`fazan search --eu`)"] = False
    if nations := next((w.nations for w in now if w.nations), ""):
        notes.append(f"this text applies in {nations} only")
    all_notes = list(dict.fromkeys(n for w in found.values() for one in w for n in one.notes))
    recent = str(int(first) - applicable.RECENT)
    notes += [f"applied elsewhere or with changes: {n.text}" for n in all_notes if n.kind == "C" and n.date > recent]
    places = [p for p in _rule_places(all_notes, first) if p[:2] != (act, path)]
    if page.born > recent and not act.startswith("eu"):
        places = list(dict.fromkeys([*_own_rules(act), *places]))
    titles, texts, unread = _rules(places)
    gaps |= unread
    rules = [part for law, title in titles for part in (f"## {law}: {title}", "", *(t + "\n" for t in texts[law]))]
    statuses = {name: found[day][0].state for name, day in days.items()}
    differs = len({"\n".join(w.plain for w in ws) for ws in found.values()}) > 1
    return applicable.Comparison(
        act=act,
        article=_label(path),
        title=f"{page.title}, {_label(path)}",
        body=[*body, RULES, "", *rules],
        act_status=statuses,
        differs=differs,
        changing_acts=[{"id": law, "rules": len(texts[law])} for law, _ in titles],
        gaps=gaps,
        source_url=page.url,
        citation_url=SITE + f"{act}/{path}",
        notes=notes,
        recent=[law for law, _ in titles],
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("uk", help="UK law from legislation.gov.uk: acts and instruments of the UK, Scotland, Wales and Northern Ireland").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by the words of its title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day")
    p.add_argument("id", help="ukpga/2015/15, or an address on legislation.gov.uk, also of one section")
    p.add_argument("--article", help='21, "regulation 29", "schedule 2 paragraph 1"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the savings the notes name", comparison)
    p.add_argument("id")
    p.add_argument("--article")
