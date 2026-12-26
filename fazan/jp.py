"""Japanese law from the e-Gov law API: `fazan law jp search|text|applicable`.

e-Gov dates the act as a whole. Each version holds only the provisions that had started by its first day, and the
supplementary provisions (附則) of the act and of the acts that changed it, which decide on older cases. It does not say which
act changed which article. Versions that start later have estimated dates and are never given as the law. No text is older
than the version in force on 1 April 2017.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import hashlib
import json
import re
from typing import Any, Iterable
import unicodedata

from lxml import etree

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.japanese import DIGITS, number
from fazan.passages import RULES, SECTION, heading

TOOL = "law"
API, WEB = "https://laws.e-gov.go.jp/api/2", "https://laws.e-gov.go.jp/law/"
OLDEST = "20170401"  # e-Gov has every version from this day on
IMAGE = "[IMAGE: see the page]"
NOTHING = "[no words on this date]"
MAX_ACTS, MAX_RULES = 6, 8  # amending acts printed when it is not known which one changed the provision, and provisions of one act
MAX_TEXTS, LARGE = 8, 5_000_000  # texts read between the dates to find the act that changed a provision, and the bytes of one too large for that
_KINDS = ("Constitution", "Act", "CabinetOrder", "ImperialOrder", "MinisterialOrdinance", "Rule", "Misc")
_N = rf"(?:\d+|{DIGITS}+)"
_LAW_NUMBER = re.compile(rf"(明治|大正|昭和|平成|令和)(元|{_N})年(?:{_N}月{_N}日)?([^第\d]+)第({_N})号")
Key = tuple[int, ...]


def _law_key(text: str) -> tuple[str, int | None, str, int | None] | None:
    """平成三〇年六月二〇日法律第五九号 and 平成三十年法律第五十九号 name the same act."""
    found = _LAW_NUMBER.search(text or "")
    return (found[1], number(found[2]), found[3], number(found[4])) if found else None


# ---------------- the source ----------------


def _get(path: str, **params: str) -> tuple[int, bytes, dict[str, str], str]:
    status, body, headers, url = cached_get(f"{API}/{path}", params=params, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    if status == 404 and not re.search(rb"40400\d", body):
        status = 502  # a 404 of the server itself, not e-Gov saying that it has no such law
    return status, body, headers, url


def _json(path: str, **params: str) -> dict[str, Any] | None:
    """An answer, or None when e-Gov says that it has nothing."""
    status, body, _, url = _get(path, **params, response_format="json")
    if status == 404:
        return None
    try:
        found = json.loads(body) if status == 200 else None
    except ValueError:
        found = None
    if not isinstance(found, dict):
        die(f"e-Gov gave no answer for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return found


def _day(text: str | None) -> str:
    return (text or "").replace("-", "")


@dataclass(frozen=True)
class Version:
    id: str
    title: str
    begins: str
    kind: str  # 1: the act itself, 3: changed by another act, 8: ended
    by: str  # the act that made this version; "" for the act itself
    by_title: str
    by_number: str
    ended: str  # "", Repeal, Expire, LossOfEffectiveness or Suspend
    remains: bool  # it keeps its force for some cases after its repeal
    enforced: bool
    comment: str  # how a start that is not settled yet is fixed

    @property
    def page(self) -> str:
        law, _, version = self.id.partition("_")
        return f"{WEB}{law}/{version}"

    @property
    def told(self) -> str:
        return f"{self.by_title or self.title} ({self.by_number})" if self.by else "the act itself, whose provisions started in steps"


def _version(row: dict[str, Any]) -> Version:
    by = row.get("amendment_law_id") or ""
    ended = row.get("repeal_status") or "None"
    return Version(
        row["law_revision_id"], row["law_title"], _day(row["amendment_enforcement_date"]), str(row.get("amendment_type")), "" if not by.strip("0") else by, row.get("amendment_law_title") or "",
        row.get("amendment_law_num") or "", "" if ended == "None" else ended, bool(row.get("remain_in_force")), row["current_revision_status"] != "UnEnforced", row.get("amendment_enforcement_comment") or "",
    )


class Law:
    """An act with its versions."""

    def __init__(self, law: str) -> None:
        found = _json(f"law_revisions/{law}")
        if not found or not found.get("revisions"):
            die(f"e-Gov has no law with the number jp/{law}. An act that only changes others has none either: its text is in the official gazette (https://www.kanpo.go.jp)", EXIT_NOT_FOUND, tool=TOOL)
        try:
            self.law = law
            self.made, self.number = _day(found["law_info"]["promulgation_date"]), found["law_info"]["law_num"]
            rows = [_version(r) for r in found["revisions"]]
        except (KeyError, TypeError):
            die(f"e-Gov sent a list of versions of jp/{law} that this program cannot read", EXIT_UPSTREAM, tool=TOOL)
        if any(not re.fullmatch(r"\d{8}", v.begins) for v in rows if v.enforced) or found["law_info"]["law_id"] != law:
            die(f"e-Gov sent a list of versions of jp/{law} without their dates, or of another law", EXIT_UPSTREAM, tool=TOOL)
        # e-Gov lists the newest first, also among those that start on one day: the last one here is the text of that day.
        self.versions = sorted((v for v in reversed(rows) if v.enforced), key=lambda v: v.begins)
        self.coming = sorted((v for v in rows if not v.enforced), key=lambda v: v.begins)
        self.id = f"jp/{law}"
        self.title = (self.versions or self.coming)[-1].title
        self.texts: dict[str, Text] = {}

    def at(self, day: str) -> Version | None:
        return next((v for v in reversed(self.versions) if v.begins <= day), None)

    def text(self, version: Version) -> "Text":
        if version.id not in self.texts:
            self.texts[version.id] = _text(self.law, version)
        return self.texts[version.id]

    def status(self, day: str) -> tuple[str, str]:
        """(state of the act on a day, why it is not simply in force)."""
        if self.made and day < self.made:
            return "not_published", "NOT YET IN FORCE on this date: the act was not published yet"
        version = self.at(day)
        if version is None:
            first = next(iter(self.versions), None)
            if first is None or first.begins >= OLDEST and (self.made >= OLDEST or first.kind == "1"):
                return "not_yet_in_force", f"NOT YET IN FORCE on this date{f': the first text starts {first.begins}' if first else ''}"
            return "unknown", f"CHECK: e-Gov has no text this old, its first one starts {first.begins}"
        if version.ended == "Suspend":
            return "not_in_force", f"CHECK: e-Gov calls the act suspended from {version.begins}"
        if version.ended or version.kind == "8":
            what = {"Repeal": "repealed", "Expire": "expired", "LossOfEffectiveness": "without effect"}.get(version.ended, "ended")
            return "not_in_force", f"NOT IN FORCE on this date: the act is {what} from {version.begins}"
        after = next((v for v in self.versions if v.begins > day), None)
        if after and after.ended in ("Expire", "LossOfEffectiveness"):  # that date is only the day e-Gov closed the file, so it documents
            return "unknown", f"CHECK: the act lost its effect at a time that e-Gov does not give, and was closed there on {after.begins}"
        return "in_force", ""


# ---------------- a text ----------------


_RAISED = str.maketrans("0123456789０１２３４５６７８９", "⁰¹²³⁴⁵⁶⁷⁸⁹" * 2)
_LOWERED = str.maketrans("0123456789０１２３４５６７８９", "₀₁₂₃₄₅₆₇₈₉" * 2)
_NUMBERS = re.compile(r"ParagraphNum|(?:Item|Subitem\d+|Class)Title|ArithFormulaNum")
_SENTENCES = re.compile(r"(?:Paragraph|Item|Subitem\d+|Class|List|Sublist\d|AmendProvision)Sentence")
_LEFT_ASIDE = ("ArticleCaption", "ArticleTitle", "ParagraphCaption", "SupplProvisionLabel", "RelatedArticleNum")


def _name(node: Any) -> str:
    return node.tag if isinstance(node.tag, str) else ""


def _inline(node: Any) -> str:
    """The words of an element, without the reading aids (Rt) printed beside rare characters."""
    out = [node.text or ""]
    for child in node:
        name = _name(child)
        if name in ("Sup", "Sub"):
            out.append(_inline(child).translate(_RAISED if name == "Sup" else _LOWERED))
        elif name in ("Fig", "ArithFormula") and not _inline(child).strip():
            out.append(IMAGE)
        elif name == "QuoteStruct":
            out.append(" ".join(_lines(child)))
        elif name == "Column":
            out.append(("　" if "".join(out).strip() else "") + _inline(child).strip())
        elif name and name != "Rt":
            out.append(_inline(child))
        # Between sentences the file has only its own line breaks.
        out.append("" if name in ("Sentence", "Column") and not (child.tail or "").strip() else child.tail or "")
    return "".join(out)


def _tidy(text: str) -> str:
    return re.sub(r"[ \t\r\n]+", " ", text).strip()


def _lines(node: Any) -> list[str]:
    """The text line by line, each paragraph and item with its number."""
    out: list[str] = []
    held = ""
    for child in node:
        name = _name(child)
        if not name or name in _LEFT_ASIDE:
            continue
        if _NUMBERS.fullmatch(name):
            held = _tidy(_inline(child))
        elif _SENTENCES.fullmatch(name):
            if words := "　".join(filter(None, (held, _tidy(_inline(child))))):
                out.append(words)
            held = ""
        elif name in ("TableRow", "TableHeaderRow"):
            out.append(" | ".join(" ".join(_lines(cell)) or _tidy(_inline(cell)) for cell in child if _name(cell)))
        elif name in ("Fig", "ArithFormula") and not _tidy(_inline(child)):
            out.append(IMAGE)
        elif not any(_name(c) not in ("Ruby", "Rt", "Line", "Sup", "Sub", "Sentence", "") for c in child.iterdescendants()):
            if words := _tidy(_inline(child)):
                out.append(words)
        else:
            out += _lines(child)
    return [*out, held] if held else out


@dataclass(frozen=True)
class Provision:
    place: str  # "" the act itself, "附則" its supplementary provisions, "附則" and the number of an act for those of that act, or "annex"
    block: str
    label: str
    title: str
    lines: tuple[str, ...]
    first: Key = ()  # 39-2 is (39, 2); a run of deleted articles goes from first to last
    last: Key = ()
    paragraph: bool = False  # a supplementary provision that has paragraphs and no articles

    @property
    def words(self) -> str:
        return "\n".join(self.lines)

    @property
    def deleted(self) -> bool:
        return self.words in ("削除", "削　除", "")


def _keys(num: str) -> tuple[Key, Key]:
    first, _, last = num.partition(":")
    one, other = (tuple(int(n) for n in part.split("_")) for part in (first, last or first))
    return one, other


def _caption(node: Any) -> str:
    """The title of an article, or the titles that its paragraphs have one by one."""
    found = [_tidy(_inline(c)) for c in (*node.iterchildren("ArticleCaption", "ParagraphCaption"), *(c for p in node.iterchildren("Paragraph") for c in p.iterchildren("ParagraphCaption")))]
    return "; ".join(re.sub(r"^（(.*)）$", r"\1", c) for c in dict.fromkeys(found) if c)


def _article(node: Any, place: str, before: str, block: str) -> Provision:
    first, last = _keys(node.get("Num"))
    return Provision(place, f"{block}art{node.get('Num')}", before + _tidy(_inline(node.find("ArticleTitle"))), _caption(node), tuple(_lines(node)), first, last)


def _supplement(node: Any) -> list[Provision]:
    told = node.get("AmendLawNum") or ""
    place, before, block = f"附則{told}", f"附則（{told}）" if told else "附則", f"suppl-{told}-" if told else "suppl-"
    out = [_article(a, place, before, block) for a in node.iter("Article")]
    paragraphs = list(node.iterchildren("Paragraph"))
    for p in paragraphs:
        n = p.get("Num") or "1"
        out.append(Provision(place, f"{block}p{n}", f"{before}第{n}項" if len(paragraphs) > 1 else before, _caption(p), tuple(_lines_of_one(p)), (int(n),), (int(n),), True))
    return out


def _lines_of_one(paragraph: Any) -> list[str]:
    holder = etree.Element("Holder")
    holder.append(etree.fromstring(etree.tostring(paragraph, with_tail=False)))
    return _lines(holder)


@dataclass
class Text:
    """One version of an act as it was read."""

    version: Version
    provisions: list[Provision]
    url: str
    body: bytes = field(repr=False)
    retrieved: str

    def find(self, wanted: "Wanted") -> Provision | None:
        found = [p for p in self.provisions if wanted.names(p)]
        if len(found) > 1:
            die(f"the text of {self.version.page} has {len(found)} provisions that {wanted.label} can mean ({', '.join(p.label for p in found[:4])}): name one of them, or read the page", EXIT_UPSTREAM if len({p.label for p in found}) == 1 else EXIT_USAGE, tool=TOOL)
        return found[0] if found else None


def _read(root: Any) -> list[Provision]:
    """Every provision of an act, in order."""
    out: list[Provision] = []
    annexes = 0
    for part in root.find(".//LawBody"):
        name = _name(part)
        if name == "Preamble":
            out.append(Provision("", "preamble", "前文", "", tuple(_lines(part))))
        elif name == "EnactStatement" and (words := _tidy(_inline(part))):
            out.append(Provision("", "enacting", "制定文", "", (words,)))
        elif name == "MainProvision":
            articles = [_article(a, "", "", "") for a in part.iter("Article")]
            out += articles or [Provision("", "main", "本則", "", tuple(_lines(part)))]
        elif name == "SupplProvision":
            out += _supplement(part)
        if name.startswith("Appdx") or name == "SupplProvision":
            for annex in [part] if name.startswith("Appdx") else [c for c in part if _name(c).startswith("SupplProvisionAppdx")]:
                annexes += 1
                titled = next((_tidy(_inline(c)) for c in annex if _name(c).endswith("Title") or _name(c) == "ArithFormulaNum"), "")
                label, _, about = re.sub(r"\s", "", titled).partition("（")
                lines = tuple(line for line in _lines(annex) if line != titled)
                out.append(Provision("annex", f"annex-{label or annexes}", label or f"別記{annexes}", about.removesuffix("）"), lines))
    seen: dict[str, int] = {}
    for at, p in enumerate(out):  # two blocks of one act, or the same table title twice
        seen[p.block] = seen.get(p.block, 0) + 1
        if seen[p.block] > 1:
            out[at] = Provision(**{**p.__dict__, "block": f"{p.block}({seen[p.block]})"})
    return [p for p in out if p.lines or p.first]


def _open(law: str, **asked: str) -> tuple[Any, bytes, dict[str, str], str] | None:
    """The file of an act; None when e-Gov says that it has none."""
    status, body, headers, url = _get(f"law_data/{law}", **asked, response_format="xml")
    if status == 404:
        return None
    try:
        root = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)) if status == 200 else None
    except etree.XMLSyntaxError:
        root = None
    if root is None or root.tag != "law_data_response" or root.find(".//LawBody") is None:
        die(f"e-Gov gave no text for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return root, body, headers, url


def _text(law: str, version: Version) -> Text:
    # Several versions can start on one day; asked for the day, e-Gov gives the one with all of their changes.
    by_day = version.begins >= OLDEST
    opened = _open(law, asof=_law._iso_date(version.begins)) if by_day else _open(version.id)
    if opened is None:
        die(f"e-Gov lists {version.page} and gives no text for it; try again later", EXIT_UPSTREAM, tool=TOOL)
    root, body, headers, url = opened
    given = root.findtext(".//revision_info/law_revision_id") or ""
    if not given.startswith(f"{law}_{version.begins}_"):
        die(f"e-Gov sent {given or 'a text without its number'} when asked for {version.id}; try again later", EXIT_UPSTREAM, tool=TOOL)
    try:
        provisions = _read(root)
    except (AttributeError, TypeError, ValueError):
        die(f"the text of {version.page} has a form that this program cannot read", EXIT_UPSTREAM, tool=TOOL)
    return Text(version, provisions, url, body, headers[RETRIEVED_AT])


# ---------------- names ----------------


def _plain_numbers(text: str) -> str:
    """別表第一 and 別表1 name the same annex."""
    text = re.sub(rf"{DIGITS}+", lambda n: str(number(n[0])), unicodedata.normalize("NFKC", re.sub(r"\s", "", text)))
    return re.sub(r"第(?=\d)|号$", "", text)


@dataclass(frozen=True)
class Wanted:
    """A provision as it was asked for."""

    label: str
    place: str = ""
    key: Key = ()
    law: tuple[Any, ...] | None = None  # the amending act whose supplementary provision is meant
    paragraph: bool | None = None

    def names(self, p: Provision) -> bool:
        if self.place == "annex":
            return p.place == "annex" and _plain_numbers(p.label) == _plain_numbers(self.label)
        if not self.key and not self.place:
            return p.label == self.label
        if self.law:
            here = p.place.startswith("附則") and _law_key(p.place) == self.law
        else:
            here = p.place == self.place
        # 附則 alone means the only one there is; of several, one has to be named.
        return here and (not self.key or p.first <= self.key <= p.last) and self.paragraph in (None, p.paragraph)


def _wanted(said: str) -> Wanted:
    """39, 39-2, 39の2, 第三十九条の二, 附則2, 附則第二条, 附則（令和四年法律第五十九号）第二条, 別表第一."""
    text = re.sub(r"\s", "", unicodedata.normalize("NFKC", said))
    if text in ("前文", "本則", "制定文"):
        return Wanted(text)
    place, law, shown = "", None, text
    if text.startswith("附則"):
        place, text = "附則", text.removeprefix("附則")
        if found := re.match(rf"\(?({_LAW_NUMBER.pattern})\)?", text):
            law, text = _law_key(found[1]), text[found.end() :]
        if not text:
            return Wanted(shown, place, (), law)
        if found := re.fullmatch(rf"第?({_N})項", text):
            return Wanted(shown, place, (number(found[1]) or 0,), law, True)
    # A paragraph or an item behind it gives the whole article.
    if found := re.fullmatch(rf"(?:articles?|art\.?)?第?({_N})条?((?:[のノ_-]{_N})*)(?:第{_N}[項号].*)?", text, re.I):
        key = tuple(number(n) or 0 for n in (found[1], *re.findall(_N, found[2])))
        written = f"第{key[0]}条" + "".join(f"の{n}" for n in key[1:])
        return Wanted(f"{'附則' if place else ''}{written}", place, key, law, False if "条" in text else None)
    if not place and re.match(r"別|付|附|様式|書式", text):
        return Wanted(shown, "annex")
    die(f"{said!r} is not a provision: write 39, 39-2 for 第三十九条の二, 附則2 for a supplementary provision, or 別表第一", EXIT_USAGE, tool=TOOL)


def _request(a: argparse.Namespace) -> tuple[Law, Wanted | None, str]:
    """(the act, the provision, the day in an address of e-Gov)."""
    named = recognise(a.id)
    if not named or named.source != "jp":
        die(f"{a.id!r} is not the number of a Japanese law: write it as jp/129AC0000000089, or its address on laws.e-gov.go.jp. Find it with `fazan search --in jp WORDS`", EXIT_USAGE, tool=TOOL)
    said = a.article
    if not said and named.provision:
        at = re.fullmatch(r"#Mp(?:-(?:Pa|Ch|Se|Ss|Di)_[\d_:]+)*-At_(\d+(?:_\d+)*).*", named.provision)
        if not at:
            die(f"{named.provision} in this address names no single article: give it with --article", EXIT_USAGE, tool=TOOL)
        said = at[1]
    dated = re.search(r"/(\d{8})_", a.id)
    return Law(named.id.removeprefix("jp/")), _wanted(said) if said else None, dated[1] if dated else ""


# ---------------- a wording on a day ----------------


@dataclass(frozen=True)
class Wording:
    state: str
    printed: str
    plain: str  # to compare two dates
    text: Text | None = None
    provision: Provision | None = None
    doubtful: bool = False  # the mark says CHECK


def _printed(p: Provision, version: Version, mark: str = "") -> str:
    if p.deleted and not mark:
        mark = "NOT IN FORCE on this date: deleted (削除)"
    lines = [NOTHING] if p.deleted else p.lines
    return "\n".join([heading(f"{p.block} — {p.label}{f': {p.title}' if p.title else ''}", [mark or f"text of the act since {version.begins}"]), *lines])


def wordings(law: Law, wanted: Wanted, days: Iterable[str]) -> dict[str, Wording]:
    """The provision on each day. Ends the run when no version read has it."""
    versions = {day: law.at(day) for day in sorted(set(days))}
    texts = {day: law.text(v) for day, v in versions.items() if v}
    held = {day: p for day, t in texts.items() if (p := t.find(wanted))}
    if not held:  # it may stand only in the newest text, or have left it
        for v in (*law.versions[-1:], *law.versions[:1]):
            if p := law.text(v).find(wanted):
                held[v.begins] = p
                break
        else:
            page = (law.at(max(versions)) or law.versions[-1]).page if law.versions else f"{WEB}{law.law}"
            die(f"{law.id} has no {wanted.label} in the versions of these dates, nor in its newest or oldest one: look at {page}", EXIT_NOT_FOUND, tool=TOOL)
    out = {}
    for day in versions:
        state, mark = law.status(day)
        near = held.get(day) or held[min(held, key=lambda d: abs(int(d) - int(day)))]
        head = heading(f"{near.block} — {near.label}", [mark])
        if day not in texts:
            out[day] = Wording(state, f"{head}\n{NOTHING}", state, doubtful=mark.startswith("CHECK"))
        elif day not in held:
            if state == "in_force":
                gone = any(d < day for d in held)
                state = "not_in_force" if gone else "not_yet_in_force"
                mark = f"{'NOT IN FORCE' if gone else 'NOT YET IN FORCE'} on this date: the act has no such provision in its text since {versions[day].begins}"
            out[day] = Wording(state, f"{heading(f'{near.block} — {near.label}', [mark])}\n{NOTHING}", state, texts[day], doubtful=mark.startswith("CHECK"))
        else:
            p = held[day]
            if p.deleted and state == "in_force":
                state = "not_in_force"
            out[day] = Wording(state, _printed(p, versions[day], mark), "\n".join([state, *([] if p.deleted else p.lines)]), texts[day], p, mark.startswith("CHECK"))
    return out


def _open_points(law: Law, day: str) -> tuple[list[str], dict[str, bool]]:
    """(changes that should have started by the day and are not in the text, open points of the day)."""
    today = _law._today8()
    missing = [f"{v.told}, planned for {_law._iso_date(v.begins)}, which e-Gov does not show as started" for v in law.coming if v.begins <= min(day, today)]
    gaps = {f"this change may be in force and is not in the text: {m}. Look at {WEB}{law.law}": True for m in missing}
    if day > today:
        ahead = "; ".join(f"{v.told}, about {_law._iso_date(v.begins)}" for v in law.coming if today < v.begins <= day)
        gaps[f"{_law._iso_date(day)} lies ahead: the words shown for it are those of today" + (f", and changes are planned before it: {ahead}" if ahead else "")] = bool(ahead)
    version = law.at(day)
    if version and version.ended and version.remains:
        gaps["e-Gov says that this act keeps its force for some cases after its end: read the rules of the act that ended it"] = False
    return missing, gaps


def _coming(law: Law) -> list[str]:
    ahead = [f"{v.told} from {'about ' if v.comment else ''}{_law._iso_date(v.begins)}" for v in law.coming if v.begins > _law._today8()]
    return [f"acts already passed will change this law, and their text is not the law yet: {'; '.join(ahead[:4])}{f'; and {len(ahead) - 4} more' if len(ahead) > 4 else ''}. See {WEB}{law.law}"] if ahead else []


# ---------------- commands ----------------


def find_laws(query: str) -> list[dict[str, str]]:
    """Laws whose title or usual short name has all the words, acts first."""
    words = sorted((w for w in query.replace("/", " ").split() if w), key=len, reverse=True)  # e-Gov reads /.../ as a pattern
    if not words:
        return []
    found = _json("laws", law_title=words[0], limit="200")
    try:
        rows = [(r["law_info"], r["revision_info"]) for r in (found or {}).get("laws", [])]
        rows = [(i, v) for i, v in rows if all(w in f"{v['law_title']} {v.get('abbrev') or ''}" for w in words)]
        order = lambda r: (  # noqa: E731
            query not in (r[1]["law_title"], *(r[1].get("abbrev") or "").split(",")), r[1]["repeal_status"] != "None", _KINDS.index(r[0]["law_type"]) if r[0]["law_type"] in _KINDS else 9, len(r[1]["law_title"]),
        )
        return [
            {"id": f"jp/{i['law_id']}", "title": f"{v['law_title']}（{i['law_num']}）", "citation_url": WEB + i["law_id"], **({"vigencia_agotada": "S"} if v["repeal_status"] != "None" else {})}
            for i, v in sorted(rows, key=order)
        ]
    except (KeyError, TypeError):
        die("e-Gov sent a list of laws that this program cannot read", EXIT_UPSTREAM, tool=TOOL)


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"No Japanese law has {a.query!r} in its title or short name. The titles are in Japanese: 民法, 消費者契約法", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def _in_a_file_name(name: str) -> str:
    """A name in Japanese leaves nothing in the name of a file, so two provisions would overwrite each other."""
    if not name:
        return ""
    plain = re.sub(r"[^A-Za-z0-9_-]+", "-", name.replace(":", "to")).strip("-")
    return f"_{plain}" if name.isascii() else f"_{plain}-{hashlib.sha256(name.encode()).hexdigest()[:6]}".replace("_-", "_")


def cmd_text(a: argparse.Namespace) -> None:
    law, wanted, dated = _request(a)
    today = _law._today8()
    day = _law._check_date8(a.as_of or dated or None, "--as-of") or today
    if day > today:
        die(f"{_law._iso_date(day)} lies ahead. e-Gov only estimates when coming changes start, so no text can be given as the law of that day", EXIT_USAGE, tool=TOOL)
    state, mark = law.status(day)
    version = law.at(day)
    if version is None:
        die(f"{law.id} has no text for {_law._iso_date(day)}. {mark}", EXIT_NOT_FOUND, tool=TOOL)
    text = law.text(version)
    if wanted:
        found = wordings(law, wanted, [day])[day]
        state, printed, shown = found.state, [found.printed], [found.provision] if found.provision else []
        label = found.provision.label if found.provision else wanted.label
    else:
        shown, label = text.provisions, ""
        printed = [_printed(p, version, mark) for p in shown]
    missing, points = _open_points(law, day)
    gaps = [*points, *([mark] if mark.startswith("CHECK") else [])]
    if any(IMAGE in p.words for p in shown):
        gaps.append(f"pictures or formulas in this text were not read: look at {version.page}")
    for told in (*gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {law.id}: {told}", tool=TOOL)
    head = [f"# {version.title}{f', {label}' if label else ''}", "", f"- **Act:** `{law.id}` ({law.number})", f"- **Citation URL:** {version.page}", f"- **Text of:** {_law._iso_date(day)}", f"- **Source:** {_law.CREDITS['jp']}"]
    head += [f"- **WARNING:** {g}" for g in gaps] + [f"- **Coming:** {c}" for c in _coming(law)]
    write_artifact(
        a.out,
        safe_filename(f"{law.id}{_in_a_file_name(shown[0].block if shown and wanted else label)}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(printed)]) + "\n",
        kind="law",
        source_url=text.url,
        retrieved_at=text.retrieved,
        source_bytes=text.body,
        citation_url=version.page,
        version_or_as_of=day,
        extra={"id": law.id, "jurisdiction": "jp", "official": True, "article": label or None, "act_status": state, "gaps": gaps, "unmerged_changes": missing},
    )


# ---------------- the rules ----------------


_MENTION = re.compile(rf"第({DIGITS}+)条((?:[のノ]{DIGITS}+)*)")
_LISTED = re.compile(rf"(?:第{DIGITS}+[項号]|前段|後段|本文|ただし書|各号|[、及びひ並又は若しくからまで])*")
_OF_A_LAW = re.compile(r"(?:法|律|令|規則|規程|典|）|」|改正[前後]の)の?$")
_OF_ITSELF = re.compile(r"(?:この(?:法律|政令|省令|府令|規則)|附則)$")
_START = re.compile(r"施行期日|施行ノ期日")
_STARTS = re.compile(r"から(?:これを)?(?:施行|適用)する|ヨリ(?:之ヲ)?施行ス")
_TRANSITION = re.compile(r"経過(?:措置|規定)|適用(?:区分|関係)|効力|なお従前の例|従前ノ例|なお(?:その|従前の)効力|施行の日(?:以後|前)|施行前")


_BRACKETS = re.compile(r"（[^（）]*）")


def names(text: str, key: Key, *, own: bool = False) -> bool:
    """Whether a rule names a provision of the act, alone, in a list or in a range: "新法第四条", "第八条から第十条まで".
    Its own articles, "附則第四条", are others. `own`: it stands in the act itself, whose articles need no name of a law."""
    if (without := _BRACKETS.sub("", text)) != text and names(without, key, own=own):
        return True  # the list goes on behind the brackets
    end, of_a_law, before = 0, False, ()
    for m in _MENTION.finditer(text):
        between = text[end : m.start()]
        listed = bool(end) and bool(_LISTED.fullmatch(between))
        ahead = text[: m.start()]
        of_a_law = of_a_law if listed else not _OF_ITSELF.search(ahead) and (own or bool(_OF_A_LAW.search(ahead)))
        here = tuple(number(n) or 0 for n in (m[1], *re.findall(f"{DIGITS}+", m[2])))
        if of_a_law and (here == key or listed and "から" in between and text[m.end() :].startswith("まで") and before <= key <= here):
            return True
        end, before = m.end(), here
    return False


@dataclass
class Rules:
    texts: dict[str, list[str]] = field(default_factory=dict)  # act -> its rules as they are printed
    titles: dict[str, str] = field(default_factory=dict)
    gaps: dict[str, bool] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def add(self, act: str, title: str, rules: list[Provision], version: Version) -> None:
        self.titles.setdefault(act, title)
        held = self.texts.setdefault(act, [])
        held += [t for p in rules[:MAX_RULES] if (t := _printed(p, version)) not in held]
        if over := rules[MAX_RULES:]:
            self.gaps[f"these supplementary provisions of {title} may say to which cases it applies, and were not printed: {', '.join(p.label + (f' {p.title}' if p.title else '') for p in over)} ({version.page})"] = False


def _sorted_rules(found: list[Provision], key: Key, own: bool = False) -> tuple[list[Provision], list[Provision], list[Provision]]:
    """(those on the start, those that name the provision, other transitional ones)."""
    starts = [p for p in found if _START.search(p.title) or not p.title and _STARTS.search(p.words) and not _TRANSITION.search(p.words)]
    hits = [p for p in found if key and p not in starts and names(p.words, key, own=own)]
    return starts, hits, [p for p in found if p not in starts and p not in hits and _TRANSITION.search(f"{p.title} {p.words}")]


def _changes(law: Law, wanted: Wanted, found: dict[str, Wording]) -> list[Version] | None:
    """The versions that brought other words into the provision between the days, found by halving the time between them.
    None: that would take too many texts, or texts too large, so nobody knows which act it was."""
    def words(v: Version) -> str:
        p = law.text(v).find(wanted)
        return p.words if p and not p.deleted else ""

    out: list[Version] = []
    read = [v for v in law.versions if v.id in {w.text.version.id for w in found.values() if w.text}]
    if any(len(law.text(v).body) > LARGE for v in read):
        return None
    for early, late in zip(read, read[1:]):
        low, high = law.versions.index(early), law.versions.index(late)
        while words(law.versions[low]) != words(law.versions[high]):
            before, after = low, high  # `after` has the later words, `before` has others
            while after - before > 1:
                if len(law.texts) >= len(read) + MAX_TEXTS:
                    return None
                middle = (before + after) // 2
                before, after = (before, middle) if words(law.versions[middle]) == words(law.versions[high]) else (middle, after)
            out.append(law.versions[after])
            high = before
    return out


def _titles(found: list[Provision]) -> str:
    return "; ".join(f"{p.label} {p.title}".strip() for p in found[:12]) + ("; ..." if len(found) > 12 else "")


def _rules(law: Law, wanted: Wanted, first: str, last: str, changes: list[Version] | None) -> Rules:
    """The supplementary provisions of the acts that changed this one from shortly before the first date to the last."""
    out = Rules()
    recent = str(int(first) - applicable.RECENT)
    window = [v for v in law.versions if recent < v.begins <= last]
    key = wanted.key if not wanted.place else ()
    newest = next((v for v in reversed(law.versions) if not v.ended and v.begins <= last), None)
    if newest is None:
        return out
    text = law.text(newest)
    young = law.made > recent or any(not v.by and v.kind == "1" for v in window)
    if young and (own := [p for p in text.provisions if p.place == "附則"]):
        starts, hits, others = _sorted_rules(own, key, own=True)
        out.add(law.id, law.title, [*starts, *hits, *others], newest)
    changers: dict[str, list[Version]] = {}
    for v in reversed(window):
        if v.by and not v.ended:
            changers.setdefault(v.by, []).append(v)
    told = lambda steps: f"{steps[0].told}, in force from {', '.join(_law._iso_date(v.begins) for v in reversed(steps))}"  # noqa: E731
    changed = {v.by for v in changes or []}
    unknown: list[list[Version]] = []  # acts of which nobody can say whether they changed this provision
    for by, steps in changers.items():
        block = [p for p in text.provisions if p.place != "附則" and p.place.startswith("附則") and _law_key(p.place) == _law_key(steps[0].by_number)]
        starts, hits, others = _sorted_rules(block, key)
        may = changes is None and any(first < v.begins for v in steps)
        if may:
            unknown.append(steps)
        if hits:
            out.add(f"jp/{by}", steps[0].by_title, [*starts, *hits], newest)
            if others:
                out.notes.append(f"{steps[0].told} has other transitional provisions, which do not name this one: {_titles(others)} ({newest.page})")
        elif (by in changed or may and len(unknown) <= MAX_ACTS) and (starts or others):
            out.add(f"jp/{by}", steps[0].by_title, [*starts, *others], newest)
        elif by in changed:
            out.gaps[f"{told(steps)}, changed this provision, and e-Gov prints no supplementary provision of it: read it in the official gazette (https://www.kanpo.go.jp)"] = False
    if unknown:
        out.gaps[f"e-Gov does not say which act changed this provision. It was one or more of these: {'; '.join(map(told, unknown))}"] = False
    if changes:
        out.notes.append("the words changed with " + "; and with ".join(f"{v.told} on {_law._iso_date(v.begins)}" for v in reversed(changes)))
    for v in (v for v in window if v.ended):
        _of_the_end(law, v, out)
    return out


def _of_the_end(law: Law, v: Version, out: Rules) -> None:
    """The rules of the act that repealed this one, when e-Gov has it."""
    opened = _open(v.by, asof=_law._iso_date(v.begins)) if v.by and v.begins >= OLDEST else None
    if opened:
        try:
            own = [p for p in _read(opened[0]) if p.place == "附則"]
        except (AttributeError, TypeError, ValueError):
            own = []
        mine = [p for p in own if law.title in p.words or _law_key(law.number) in {_law_key(m[0]) for m in _LAW_NUMBER.finditer(p.words)} or re.search(r"旧法|廃止前", p.words)]
        if mine:
            by = Version(**{**v.__dict__, "id": opened[0].findtext(".//revision_info/law_revision_id") or v.by})
            out.add(f"jp/{v.by}", v.by_title, mine, by)
            return
    who = v.told if v.by else "a rule that e-Gov does not name"
    out.gaps[f"the act ended on {_law._iso_date(v.begins)} by {who}, and e-Gov has no provision of it on older cases: read it in the official gazette (https://www.kanpo.go.jp)"] = False


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    law, wanted, _ = _request(a)
    if not wanted:
        die(f"which provision? For example `fazan compare {law.id} 4`, or `fazan compare {law.id} 39-2` for 第三十九条の二", EXIT_USAGE, tool=TOOL)
    first, last = min(days.values()), max(days.values())
    found = wordings(law, wanted, days.values())
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
    body: list[str] = []
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name, d in days.items() if d == day), "", words, ""]
    gaps: dict[str, bool] = {}
    for day, w in found.items():
        gaps |= _open_points(law, day)[1]
        if w.doubtful:
            gaps[f"on {_law._iso_date(day)}: {law.status(day)[1].removeprefix('CHECK: ')}"] = True
    if len({w.text.version.id for w in found.values() if w.text}) > 1 and any(IMAGE in w.printed for w in found.values()):
        gaps["this provision holds pictures or formulas that were not read, and the act changed between the dates: compare them on the site"] = True
    differs = len({w.plain for w in found.values()}) > 1
    rules = _rules(law, wanted, first, last, _changes(law, wanted, found))
    gaps |= rules.gaps
    printed = [line for texts in rules.texts.values() for t in texts for line in t.splitlines() if not line.startswith("#")]
    newest = next((w for _, w in sorted(found.items(), reverse=True) if w.text), None)
    label = next((w.provision.label for _, w in sorted(found.items(), reverse=True) if w.provision), wanted.label)
    page = newest.text.version.page if newest else f"{WEB}{law.law}"
    return applicable.Comparison(
        act=law.id,
        article=label,
        title=f"{law.title}, {label}",
        body=[*body, RULES, "", *(part for act, texts in rules.texts.items() for part in (f"## {act}: {rules.titles[act]}", "", *(t + "\n" for t in texts)))],
        act_status={name: found[day].state for name, day in days.items()},
        differs=differs or any(first < d <= last for line in printed for d in applicable.rule_dates(line)),
        changing_acts=[{"id": act, "rules": len(texts)} for act, texts in rules.texts.items()],
        gaps=gaps,
        source_url=newest.text.url if newest else f"{API}/law_revisions/{law.law}",
        citation_url=page,
        notes=[*rules.notes, *_coming(law)],
        recent=[*rules.texts],
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("jp", help="Japanese law from e-Gov, each provision as it stood on a day from April 2017 on, in Japanese").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by Japanese words of its title, or by its usual short name")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day")
    p.add_argument("id", help="jp/129AC0000000089: the number of e-Gov with jp/ in front, or an address on laws.e-gov.go.jp, also of one article")
    p.add_argument("--article", help="39, 39-2 for 第三十九条の二, 附則2 for a supplementary provision, 別表第一 for an annex")
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the supplementary provisions (附則) of the acts that changed the law", comparison)
    p.add_argument("id")
    p.add_argument("--article")
