"""German federal law from Gesetze im Internet: `fazan law de search|text|applicable`.

The Federal Ministry of Justice gives each act as one file with today's words. The file says which act changed it last, and which
passed changes are not in it yet, but not which section was changed, nor when. So an earlier day is proven only when the whole act
was not changed since, or when the file was already made. For all other days a comparison is `incomplete`.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import io
import re
from typing import Any
import zipfile

from lxml import etree

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die
from fazan.act import recognise
from fazan.one_text import Change, Law, Provision, absent, add_parser as add_commands, ranked

TOOL = "law"
SITE = "https://www.gesetze-im-internet.de/"
MAX_FILE = 60_000_000  # of one act. The Civil Code had 2.5 MB in December 2026
LIMITS = (
    "this source has only today's text of the act and does not say which sections its last change touched. The ministry says that long changes can take some time until they are in the text. "
    "Say in the answer that older wordings were not found here. The law of the states is not here either",
)
_DAY = r"(\d{1,2})\.(\d{1,2})\.(\d{4})"
_ACT = re.compile(rf"(?P<by>(?:Art\.|§|Artikel)[^;]*? )?(?P<kind>(?:G|V|Bek|Gesetz|Verordnung|Beschl|BVerfGE)\b\.?) (?:v\.|vom) {_DAY}(?P<rest>[^;]*)")
_FROM = re.compile(rf"\b(?:mWv|ab|mit Wirkung (?:vom|von)) {_DAY}")
_MISSING = re.compile(r"noch nicht (?:berücksichtigt|eingearbeitet)|nicht ausführbar", re.I)
_UNFINISHED = re.compile(r"noch nicht abschließend bearbeitet", re.I)
_GONE = re.compile(r"^\(?\s*(?:weggefallen|aufgehoben|gegenstandslos)\b", re.I)
_BLOCKS = {"P", "DL", "DT", "DD", "LA", "table", "row", "BR", "Title", "pre", "Ident", "Revision", "TOC"}
_OUT = {"FnR", "Footnotes", "fussnoten"}


def _flat(words: str) -> str:
    return " ".join(words.split())


def _day8(d: str, m: str, y: str) -> str:
    return f"{y}{int(m):02d}{int(d):02d}"


def _file(slug: str) -> tuple[Any, bytes, str, str]:
    """(the root of the file, the archive as it came, when it came, its address)."""
    url = f"{SITE}{slug}/xml.zip"
    status, body, headers, _ = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, largest=MAX_FILE, tool=TOOL)
    if status == 404:
        die(f"gesetze-im-internet.de has no act {slug!r} in force. Its names are mostly the abbreviation, with a year when there were several acts: find it with `fazan search --in de WORDS`", EXIT_NOT_FOUND, tool=TOOL)
    try:
        if status != 200:
            raise ValueError
        with zipfile.ZipFile(io.BytesIO(body)) as held:  # read in memory, never unpacked to the disk; images are left out
            files = [f for f in held.infolist() if f.filename.lower().endswith(".xml")]
            if len(files) != 1 or files[0].file_size > MAX_FILE:
                raise ValueError
            root = etree.fromstring(held.read(files[0]), etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=True))
        if root.tag != "dokumente" or root.find("norm") is None:
            raise ValueError
    except (zipfile.BadZipFile, etree.XMLSyntaxError, ValueError, RuntimeError, NotImplementedError, EOFError, OSError):
        die(f"gesetze-im-internet.de gave no readable text for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return root, body, headers[RETRIEVED_AT], url


def lines_of(node: Any) -> list[str]:
    """The text line by line, each point of a list behind its number."""
    out: list[str] = []
    held: list[str] = []

    def flush() -> None:
        if words := _flat("".join(held)):
            out.append(words)
        held.clear()

    def walk(e: Any) -> None:
        held.append(e.text or "")
        for child in e:
            tag = child.tag if isinstance(child.tag, str) else ""
            if not tag or tag in _OUT:
                pass
            elif tag == "row":
                flush()
                cells = [_flat(" ".join(lines_of(cell))) for cell in child.iter("entry")]
                if any(cells):
                    out.append(" | ".join(cells))
            elif tag == "DT":
                flush()
                walk(child)
                held.append(" ")
            elif tag in ("DD", "LA") and not re.search(r"\w{3}", "".join(held)):  # the words of a point go behind its number
                walk(child)
                if tag == "DD":
                    flush()
            elif tag == "SUP" and re.fullmatch(r"\s*\d+[a-z]?\s*", "".join(child.itertext())) and re.match(r"[^\W\d_]|[„(\"§]", child.tail or "") and not re.search(r"\w$", "".join(held)):
                pass  # the number of a sentence, set small before it, which nobody quotes
            elif tag == "IMG":
                flush()
                out.append("[IMAGE: see the page]")
            elif tag in ("SUP", "SUB") and re.search(r"[\w)]$", "".join(held)) and re.fullmatch(r"[\d,.+-]+", "".join(child.itertext()).strip()):
                held.append(("^" if tag == "SUP" else "_") + "".join(child.itertext()).strip())  # m², not m2
            elif tag in _BLOCKS:
                flush()
                walk(child)
                flush()
            else:
                walk(child)
            held.append(child.tail or "")

    walk(node)
    flush()
    return out


def changes(root: Any) -> tuple[list[Change], list[Change], list[str]]:
    """(the acts named as the last changes, passed changes that the text lacks, all that the head of the file says of its state)."""
    done: list[Change] = []
    coming: list[Change] = []
    told = []
    for state in root.find("norm").iter("standangabe"):
        kind, words = (_flat(state.findtext(k) or "") for k in ("standtyp", "standkommentar"))
        told.append(f"{kind}: {words}")
        lacks = bool(_MISSING.search(words))
        found = list(_ACT.finditer(words))
        for m in found:
            made = _day8(*m.group(3, 4, 5))
            starts = [_day8(*d) for d in _FROM.findall(words)]
            (coming if lacks else done).append(Change(_flat(m[0]), made, max(starts, default="") if not lacks else min(starts, default="")))
        if not found and kind != "Neuf":  # not understood: nothing earlier is proven
            (coming if lacks else done).append(Change(words[:200] or kind, _law._today8()))
    return done, coming, told


def _begins(root: Any) -> Change:
    """The act itself. The proof of its text ("Textnachweis ab") begins on its first day, or later when the act is older than the database."""
    first = root.find("norm")
    made = (first.findtext(".//ausfertigung-datum") or "").replace("-", "")
    made = made if re.fullmatch(r"\d{8}", made) else _law._today8()
    proof = re.search(rf"Textnachweis(?: Geltung)?\s*ab:\s*{_DAY}", _flat(" ".join(x for f in first.iter("fussnoten") for x in f.itertext())))
    starts = _day8(*proof.groups()) if proof else ""
    return Change("the act itself, whose text the source has from then on" if starts else "the act itself", made, starts if starts >= made else "", firm=True)


def _wanted(norms: list[Any], article: str) -> list[Any]:
    said = re.sub(r"^(?:§+|__|art_|art(?:ikel|\.)?|paragraph)\s*", "", re.sub(r"\s*(?:\(\d+\w*\)|\b(?:abs|satz|s|nr)\b\.?\s*\d).*$", "", article.strip(), flags=re.I), flags=re.I)
    said = re.sub(r"\s", "", said).lower()
    def number(n: Any) -> str:
        return re.sub(r"\s", "", re.sub(r"^(?:§+|Art(?:ikel|\.)?)\s*", "", _flat(n.findtext("metadaten/enbez") or ""))).lower()
    return [n for n in norms if number(n) == said]


def _provision(norm: Any, done: list[Change], coming: list[Change], told: list[str], alone: bool) -> Provision | None:
    named = _flat(norm.findtext("metadaten/enbez") or "")
    title = _flat("".join(norm.find("metadaten/titel").itertext())) if norm.find("metadaten/titel") is not None else ""
    content = norm.find("textdaten/text")
    lines = lines_of(content) if content is not None else []
    gone = bool(_GONE.match(title) or re.match(r"^\(X+\)", named) or lines and len(lines) == 1 and _GONE.match(lines[0]))
    if not named and not lines or not lines and not gone and not alone:
        return None
    notes = [_flat(f) for part in norm.iter("fussnoten") for f in lines_of(part)] + [_flat("".join(f.itertext())) for f in norm.iter("Footnote")]
    label = re.sub(r"^\(X+\)\s*", "", named) or "text without a section"
    open_ = () if lines or gone else ("the source has only the heading of this provision, not its words",)
    return Provision(re.sub(r"\s", "", label), label, title, () if gone else tuple(lines), (*notes, *told), tuple(done), tuple(coming), gone=gone, open=open_)


def read(asked: str, article: str | None) -> Law:
    named = recognise(asked)
    if not named or named.source != "de":
        die(f"{asked!r} is not a German act: write de/bgb, or its address on gesetze-im-internet.de. Find it with `fazan search --in de WORDS`", EXIT_USAGE, tool=TOOL)
    slug = named.id.partition("/")[2]
    article = article or named.provision
    root, body, retrieved, url = _file(slug)
    first = root.find("norm")
    title = _flat(first.findtext("metadaten/langue") or first.findtext("metadaten/jurabk") or slug)
    short = _flat(first.findtext("metadaten/amtabk") or first.findtext("metadaten/jurabk") or "")
    title += f" ({short})" if short and short != title else ""
    shown = (root.get("builddate") or "")[:8]
    if not re.fullmatch(r"\d{8}", shown):
        die(f"the file {url} does not say when it was made; try again later", EXIT_UPSTREAM, tool=TOOL)
    done, coming, told = changes(root)
    # The head names only the act passed last. One passed before it can have started later, so its day proves nothing earlier.
    done = [_begins(root), *(replace(c, starts="") if c.starts <= shown else c for c in done)]
    link = f"{SITE}{slug}/"
    norms = root.findall("norm")
    chosen = _wanted(norms, article) if article else norms
    if article and not chosen:
        absent(named.id, article, link)
    provisions = [p for n in chosen if (p := _provision(n, done, coming, told if article else [], bool(article)))]
    if not provisions:
        die(f"{url} has no text that can be read here: look at {link}", EXIT_UPSTREAM, tool=TOOL)
    if article and (m := re.fullmatch(r"(§|Art|Artikel)(\d+\w*)", provisions[0].pid)):
        link += f"{'__' if m[1] == '§' else 'art_'}{m[2]}.html"
    unfinished = [t for t in told if _UNFINISHED.search(t)]
    open_ = (f"the source says that it has not finished its work on {len(unfinished)} of the last changes: {unfinished[0]!r}. Compare the words with the act in the Bundesgesetzblatt",) if unfinished else ()
    return Law(named.id, title, link, url, retrieved, body, shown, "", tuple(provisions), one=bool(article), whole=True, limits=(*LIMITS, *open_))


def find_laws(query: str) -> list[dict[str, str]]:
    """Acts and ordinances by the words of their title, or by the name of their folder, which is mostly the abbreviation."""
    url = f"{SITE}gii-toc.xml"
    status, body, _, _ = cached_get(url, timeout=90.0, ttl_s=1800, min_interval_s=1.0, largest=MAX_FILE, tool=TOOL)
    try:
        root = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)) if status == 200 else None
    except etree.XMLSyntaxError:
        root = None
    rows = []
    for item in root.iter("item") if root is not None else ():
        if m := re.search(r"gesetze-im-internet\.de/([^/]+)/xml\.zip", item.findtext("link") or ""):
            rows.append({"id": f"de/{m[1]}", "title": _flat(item.findtext("title") or ""), "citation_url": f"{SITE}{m[1]}/"})
    if not rows:
        die(f"gesetze-im-internet.de gave no list of its acts (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    exact = [r for r in rows if r["id"] == f"de/{query.lower()}" or re.fullmatch(rf"de/{re.escape(query.lower())}_(?:\d{{4}}|\d)", r["id"])]
    return list({r["id"]: r for r in [*exact, *ranked(rows, query)]}.values())


def add_parser(top: argparse._SubParsersAction) -> None:
    add_commands(top, "de", "German federal law from Gesetze im Internet: today's text. It proves an earlier day only when the act was not changed since", read, find_laws)
