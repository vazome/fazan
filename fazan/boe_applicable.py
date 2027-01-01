"""`fazan law boe applicable`: the wordings of a Spanish act, the rules on its start and the court rulings on it, for `applicable`."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import hashlib
import re
from typing import Any, Callable, Iterable

from lxml import etree

from fazan import _law, applicable, boe
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, cached_get, die, run_memo, with_ctx
from fazan.applicable import Comparison
from fazan.args import Once
from fazan.passages import ANNULLED, BOE_NOTE, COURTS, NO_RULES, RULES, SECTION, judgments, read, rulings

_BOE_START = re.compile(
    r"entr\w+ en vigor|(?:aplicables?|aplicar[aá]n?|de aplicaci[oó]n|efectos|exigibles?|eficacia)\b[^.]{0,80}(?:\ba partir\b|\bdesde\b|\bhasta\b|\d{4}\b|\bmeses\b|\baños?\b)", re.I
)


def _names(titles: Iterable[str]) -> re.Pattern[str] | None:
    """Finds the articles compared, by number, in the words of another provision."""
    ordinal = rf"\s?{_law.ORDINAL}\b"
    others = rf"(?:\d+(?:{ordinal})?[.\wºª)]*(?:,|\s(?:y|e|o|u|a|al)\b|\s)\s*)*"  # "artículos 16.2, 17 bis y 82"
    numbers = [m[1] for title in titles if (m := re.match(rf"(?:art[ií]culo|art\.|a)?\s*(\d+(?:{ordinal})?)", title.strip(), re.I))]
    return re.compile("|".join(rf"\bart(?:[ií]culos?|s?\.)\s+{others}(?<![\d./]){re.escape(n)}(?![\d/]|{ordinal})" for n in numbers), re.I) if numbers else None


def _is_rule(title: str, words: str, names: re.Pattern[str] | None, compared: bool = False) -> bool | None:
    """Whether a provision can say which cases a law governs, so that it is printed. None: an additional or final
    provision with a date that is not about the article compared, so it is only listed."""
    if "transitoria" in title or "final" in title and _BOE_START.search(words[:600]):
        return True
    if not ("final" in title or "adicional" in title) or not (_BOE_START.search(words) or _law.LIMIT.search(words)):
        return False
    return True if compared or names and names.search(words) else None


def _only_listed(act: str, article: str, listed: list[str]) -> list[str]:
    """The note that names the provisions which are not printed."""
    if not listed:
        return []
    return [f"{len(listed)} additional or final provisions of {act} hold a date and do not name the article compared ({article}), so they are not printed below; read those that could matter with `fazan law boe text {act}`: {'; '.join(listed)}"]


def _boe_diario_rules_from_text(text: str, names: re.Pattern[str] | None = None) -> tuple[list[str], list[str]]:
    """(rules, first words of the provisions that are only listed)"""
    parts = re.split(r"\n\n(?=(?:Art[ií]culo|Disposici[oó]n|CAP[IÍ]TULO|T[IÍ]TULO|ANEXO)\b)", text)
    kinds = [(p, _is_rule(boe._normalize_boe_title(p[:40]), p, names)) for p in parts if re.match(r"Disposici[oó]n", p, re.I)]
    keep = [p for p, kind in kinds if kind]
    listed = [p.partition("\n")[0][:80] for p, kind in kinds if kind is None]
    if not keep:
        # Treaties and protocols (e.g. Protocol No. 15 to the ECHR) put entry-into-force and transitional rules in numbered Articles.
        keep = [
            p for p in parts
            if re.match(r"Art[ií]culo\s+\d+", p, re.I)
            and re.search(r"entr\w+ en vigor|no se aplicar[aá]|se aplicar[aá] a partir|transitori", p, re.I)
        ]
    return keep, listed


def _with_start(rules: list[str], meta: dict[str, str]) -> list[str]:
    """The rules, with the sentence that dates the act when BOE's record does not."""
    told = meta["start_in_text"]
    return [*rules, told] if told and not any(told in r for r in rules) else rules


def _boe_rules_diario(boe_id: str, names: re.Pattern[str] | None) -> tuple[str, list[str], list[str]]:
    status, xml, _, _ = cached_get(
        boe.BOE_DIARIO_XML, params={"id": boe_id}, headers={"Accept": "application/xml"}, ttl_s=86400, min_interval_s=0.3, tool=_law.TOOL
    )
    if status != 200:
        raise SystemExit(EXIT_NOT_FOUND)
    meta, text = boe._extract_boe_diario_xml(xml, boe_id)
    rules, listed = _boe_diario_rules_from_text(text, names)
    return meta["titulo"], _with_start(rules, meta), listed


def _boe_root(boe_id: str) -> Any | None:
    """The consolidated text of an act with every wording it has had; None when BOE does not consolidate it."""
    xml, _, _ = boe._boe_get(f"/legislacion-consolidada/id/{boe_id}/texto", "application/xml", ttl_s=_law.FRESH_S, allow_404=True)
    return None if xml is None else etree.fromstring(xml)


def _boe_rule_blocks(root: Any, days: Iterable[str], names: re.Pattern[str] | None, compared: set[str] = frozenset()) -> tuple[list[tuple[str, str]], list[str]]:
    """((block id, text) of each rule, as it stands today and as it stood on each of the days; the provisions that are only listed)."""
    versions = boe._boe_versions(root)
    keep, listed = [], []
    for block in root.xpath("//*[local-name()='bloque']"):
        # Without a title, the first line of any of its wordings can give it.
        first_lines = (" ".join("".join(p.itertext()).split()) for p in block.xpath("./*[local-name()='version']/*[local-name()='p'][1]"))
        title = boe._normalize_boe_title(block.get("titulo") or next((line[:200] for line in first_lines if line.startswith("Disposici")), ""))
        if not re.search("transitoria|final|adicional", title):
            continue
        bid, xml, printed = block.get("id") or "", etree.tostring(block), set()
        wordings: list[str] = []
        kinds: set[bool | None] = set()
        for day in ("", *sorted(set(days), reverse=True)):
            text, counts = boe._extract_boe_xml(xml, as_of=day or None, show_removed=True, act_versions=versions)
            if applicable.plain(text) in printed or not counts["included"]:
                continue
            printed.add(applicable.plain(text))
            wordings.append(text.strip())
            kinds.add(_is_rule(title, applicable.plain(text), names, bid in compared))
        # What is a rule in one wording is printed in all: "(Anulada)" alone says that a court annulled the others.
        if True in kinds:
            keep += [(bid, text) for text in wordings]
        elif None in kinds:
            listed.append(f"`{bid}` {applicable.plain(wordings[0]).partition(chr(10))[0][:80]}")
    return keep, listed


def boe_rules(boe_id: str, days: Iterable[str], names: re.Pattern[str] | None) -> tuple[str, list[tuple[str, str]], list[str], Any | None]:
    """(title, rules by block id, the provisions that are only listed, the act), from its consolidated or original text."""
    root = _boe_root(boe_id)
    if root is None:
        title, passages, listed = _boe_rules_diario(boe_id, names)
        return title, [("", text) for text in passages], listed, None
    return _boe_meta(boe_id, ttl_s=_law.FRESH_S).get("titulo") or boe_id, *_boe_rule_blocks(root, days, names), root


def _boe_meta(boe_id: str, ttl_s: int = 0) -> dict[str, Any]:
    j, _, _ = boe._boe_json(f"/legislacion-consolidada/id/{boe_id}/metadatos", ttl_s=ttl_s)
    data = (j or {}).get("data") or {}
    return data[0] if isinstance(data, list) else data


# BOE's labels for later references. 150 consolidated acts (1,883 references) used 23 of them; courts: 470, 530, 552, 693, 694.
_COURT_LABEL = re.compile(r"DECLARA|ANULA|cuesti[oó]n|recurso|conflicto|impugnaci", re.I)
_COURT_WORDS = re.compile(r"nulidad|\banula|inconstitucional|\bsentencias?\b|\btribunal (?:constitucional|supremo)\b|\bauto de\b", re.I)
_LAW_LABEL = re.compile(r"MODIFICA|CONFORMIDAD|EN RELACI|DEROGA|AÑADE|CORRIGE|CORRECCI|INTERPRETA|DESARROLLA|PUBLICA|AMPL[IÍ]A|SUPRIME|ACTUALIZA|SUSTITUYE|SIN EFECTO|SUSPENDE|PRORROGA", re.I)
_CHANGES_ACT = re.compile(r"DEROGA|MODIFICA|SUPRIME|CORRIGE|CORRECCI|AÑADE|SUSTITUYE|SIN EFECTO|SUSPENDE|PRORROGA", re.I)
_WHOLE_ACT = re.compile(r"\b(?:de|con|contra) la norma\b", re.I)


def _is_court(boe_id: str, label: str, words: str) -> bool | None:
    """Whether a reference is to a court's document. None: not known, so it is shown, and still counts as an amending act."""
    if boe_id.startswith("BOE-T-") or _COURT_LABEL.search(label):
        return True
    if _LAW_LABEL.search(label) and not _COURT_WORDS.search(words):
        return False
    # A label not seen before, or a law whose description mentions a court: BOE's type of the document itself decides.
    try:
        status, xml, _, _ = cached_get(
            boe.BOE_DIARIO_XML, params={"id": boe_id}, headers={"Accept": "application/xml"}, ttl_s=86400, min_interval_s=0.3, tool=_law.TOOL
        )
        return boe.is_judicial(boe._extract_boe_diario_xml(xml, boe_id)[0]) if status == 200 else None
    except SystemExit:
        return None


def doc_key(boe_id: str) -> str:
    """Year and number: BOE writes the same judgment as BOE-A-1990-624 in one place and BOE-T-1990-624 in another."""
    return re.sub(r"^BOE-[A-Z]-", "", boe_id)


@dataclass(frozen=True)
class _Ref:
    """A later act, judgment or challenge as BOE lists it."""

    id: str
    label: str
    words: str
    court: bool | None  # None: not known

    @property
    def effect(self) -> str:
        return f"{self.label} {self.words}".strip()


@dataclass(frozen=True)
class _Later:
    refs: list[_Ref]
    complete: bool  # False: BOE gave no list, or a row without its document, label or description


def _boe_later(boe_id: str) -> _Later:
    """Every later act, judgment and challenge BOE lists for an act. What a broken row still says is kept."""
    j, _, _ = boe._boe_json(f"/legislacion-consolidada/id/{boe_id}/analisis", ttl_s=_law.FRESH_S, allow_404=True)
    if j is None:
        status, xml, _, _ = cached_get(
            boe.BOE_DIARIO_XML, params={"id": boe_id}, headers={"Accept": "application/xml"}, ttl_s=_law.FRESH_S, min_interval_s=0.3, tool=_law.TOOL
        )
        rows = boe._extract_boe_diario_analisis(xml, boe_id)["referencias"]["posteriores"] if status == 200 else None
        return _later_refs(rows)
    data = j.get("data")
    data = data[0] if isinstance(data, list) and data else data
    found = data.get("referencias") if isinstance(data, dict) else None
    if not isinstance(found, dict):  # without later references BOE writes "posteriores": null, or leaves it out
        return _Later([], False)
    rows: list[Any] = []
    complete = True
    for group in boe._as_list(found.get("posteriores")):
        if isinstance(group, dict) and "posterior" in group:
            rows += boe._as_list(group["posterior"])
        else:  # not BOE's layout: read it as the reference it may be
            rows.append(group)
            complete = False
    later = _later_refs(rows)
    return _Later(later.refs, later.complete and complete)


def _later_refs(rows: list[Any] | None) -> _Later:
    refs, complete = [], rows is not None
    for r in rows or []:
        r = r if isinstance(r, dict) else {}
        ref, label = str(r.get("id_norma") or ""), str(boe._boe_field_text(r.get("relacion")) or "")
        words = " ".join(str(r.get("texto") or "").split())
        complete = complete and bool(ref and label and words)
        if ref or label or words:
            refs.append(_Ref(ref, label, words, _is_court(ref, label, words) if ref and label else None))
    return _Later(refs, complete)


def _boe_links(root: Any) -> dict[str, dict[str, list[str]]]:
    """Document -> the provisions BOE attaches it to, by id, with BOE's notes: from every wording a provision has had."""
    links: dict[str, dict[str, list[str]]] = {}
    for block in root.xpath("//*[local-name()='bloque']"):
        bid = block.get("id") or ""
        for version in block.xpath("./*[local-name()='version']"):
            if version.get("id_norma"):
                links.setdefault(doc_key(version.get("id_norma")), {}).setdefault(bid, [])
        for quote in [block] if block.get("tipo") == "nota_inicial" else block.iter("{*}blockquote"):
            if quote.get("class") == "sangrado":
                continue
            for line in quote.xpath(".//*[local-name()='p']") or [quote]:
                note = " ".join("".join(line.itertext()).split())
                for ref in {**dict.fromkeys(re.findall(r"BOE-[A-Z]-\d{4}-\d+", note)), **judgments(note)}:
                    notes = links.setdefault(doc_key(ref), {}).setdefault(bid, [])
                    if note not in notes:
                        notes.append(note)
    return links


@dataclass
class _Courts:
    """Court references on one act, sorted by where BOE attaches them. None is ever dropped."""

    here: list[str] = field(default_factory=list)  # attached to a provision that is compared or printed as a rule, or to the whole act: one gap each
    elsewhere: list[str] = field(default_factory=list)  # attached only to other provisions: printed
    unplaced: list[tuple[str, str]] = field(default_factory=list)  # (id, line) attached to none: printed, and one gap for all
    keys: set[str] = field(default_factory=set)  # certainly a court's, so never an amending act


def _boe_courts(act: str, later: list[_Ref], root: Any | None, watched: set[str]) -> _Courts:
    out = _Courts()
    links = _boe_links(root) if root is not None else {}
    blocks_xml = root.xpath("//*[local-name()='bloque']") if root is not None else []
    titles = {b.get("id"): b.get("titulo") or b.get("id") for b in blocks_xml}
    whole = {b.get("id") for b in blocks_xml if b.get("tipo") == "nota_inicial"}  # BOE's opening note speaks of the act as a whole
    refs = {r for r in later if r.court is not False}
    listed = {doc_key(r.id) for r in later}
    # A note can name a judgment by its number alone, when another note or the list gives its id.
    numbers = {which: doc_key(ref) for blocks in links.values() for notes in blocks.values() for n in notes for ref, which in judgments(n).items() if which and which != ref}
    numbers |= {which: doc_key(r.id) for r in refs if r.id for which in rulings(r.words)[-1:]}
    for which in links.keys() & numbers.keys():
        for bid, notes in links.pop(which).items():
            known = links.setdefault(numbers[which], {}).setdefault(bid, [])
            known += [n for n in notes if n not in known]
    # Some judgments stand only in the note of a provision, not in BOE's list for the act.
    for key, blocks in links.items():
        notes = [n for bid in blocks for n in blocks[bid] if _COURT_WORDS.search(n) or any(doc_key(i) == key for i in judgments(n))]
        if notes and key not in listed:
            boe_id = next((i for i in re.findall(r"BOE-[A-Z]-\d{4}-\d+", notes[0]) if doc_key(i) == key), key)
            named = any(doc_key(i) == key for n in notes for i in judgments(n))
            refs.add(_Ref(boe_id, "", notes[0], named or _is_court(boe_id, "", notes[0])))
    refs = {r for r in refs if r.court is not False}
    out.keys = {doc_key(r.id) for r in refs if r.court}
    for r in sorted(refs, key=lambda r: (r.id, r.effect)):
        name = r.id if r.id and r.id != r.words else "a document BOE does not name"
        blocks = links.get(doc_key(r.id), {})
        mine = sorted(blocks.keys() & (watched | whole))
        for bid in mine:
            words = " | ".join(dict.fromkeys([r.effect, *blocks[bid]]))
            out.here.append(f"{name} on {act}, {'the whole act' if bid in whole else titles[bid]}: {words}. Read it: annulled words stay printed in BOE's text")
        if not mine and _WHOLE_ACT.search(r.words):
            out.here.append(f"{name} on {act}, the whole act: {r.effect}. Read it: annulled words stay printed in BOE's text")
        elif blocks and not mine:
            out.elsewhere.append(f"{name} on {act} ({'; '.join(str(titles[b]) for b in sorted(blocks))}): {r.effect}")
        elif not blocks:
            out.unplaced.append((r.id, f"{name} on {act}: {r.effect}"))
    return out


# A court took words out of force; a challenge "de inconstitucionalidad" alone did not.
_LIMITS = re.compile(r"\bsuspen|\bnulidad|\bnul[oa]s?\b|\banula|\binconstitucional(?:es)?\b|declara\w* (?:la )?inconstitucionalidad|\bse interprete|\binterpretad[oa]s? ", re.I)
# Numbers in BOE's words on a judgment that are never the number of an article: days, paragraphs, cases.
_NO_ARTICLE = r"\b\d{1,2} de (?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|sep?tiembre|octubre|noviembre|diciembre)\b|\bp[aá]rrafos? \d+(?: y \d+)*|\b(?:cuesti[oó]n(?:es)?|recursos?)\b(?: acumulad[ao]s)? \d[\d/, y]*"


def _naming(article: str | None) -> Callable[[str], bool]:
    """Whether BOE's words on a later document name the number of the article."""
    number = re.search(r"\d+", article or "")
    words_of = article if article and not number and len(article) > 4 else ""
    named = re.compile(rf"(?<![\d./]){number[0]}(?![\d/])" if number else rf"\b{re.escape(words_of)}\b" if words_of else r"(?!)", re.I)
    other = re.compile(_NO_ARTICLE + (r"|\bdisposici[oó]n(?:es)? [^\W\d]+ \d+(?:(?:, | [ye] )\d+)*\b" if re.match(r"\d", article or "") else ""), re.I)
    return lambda words: bool(named.search(other.sub("", words)))


def _limiting(courts: _Courts, article: str) -> list[str]:
    """Rulings that BOE ties to no provision and whose words name the article compared as suspended, annulled or limited: each
    becomes an open point of its own."""
    names = _naming(article)
    found = [(ref, line) for ref, line in courts.unplaced if _LIMITS.search(line) and names(line.partition(": ")[2])]
    courts.unplaced = [u for u in courts.unplaced if u not in found]
    courts.here += [f"{line}. Read it: BOE prints the words of the provision as if nothing had happened" for _, line in found]
    return [ref for ref, _ in found]


def _court_doubt(courts: _Courts, article: str | None) -> list[str]:
    """Why the words printed may not be the law, from what BOE says about judgments."""
    whole = [line for line in courts.here if ", the whole act: " in line and _LIMITS.search(line.partition(": ")[2])]
    limiting = _limiting(courts, article) if article else []
    return [
        *([f"BOE reports a court decision that suspends, annuls or limits the provision compared, {article} ({', '.join(limiting)}), and still prints the words"] if limiting else []),
        *([f"BOE reports a court decision that suspends, annuls or limits the whole act, and still prints the words: {whole[0][:200]}"] if whole else []),
    ]


def _court_section(courts: list[_Courts], article: str | None) -> tuple[list[str], list[str]]:
    """(lines to print, gaps). The lines are BOE's notes, so nobody can quote them as the law."""
    gaps = [g for c in courts for g in c.here]
    elsewhere = [line for c in courts for line in c.elsewhere]
    # The number of the article only decides what is read first.
    naming = _naming(article)
    names = lambda line: naming(line.partition(": ")[2])  # noqa: E731
    unplaced = sorted((line for c in courts for _, line in c.unplaced), key=lambda line: (not names(line), line))
    body: list[str] = []
    if elsewhere:
        body += [f"### {len(elsewhere)} on other provisions, named by BOE in brackets", "", *(BOE_NOTE + line for line in elsewhere), ""]
    if unplaced:
        ids = {ref for c in courts for ref, _ in c.unplaced}
        # The gap is named after everything in the list: one more challenge, or a new outcome, asks for a new look.
        members = hashlib.sha256("\n".join(sorted(re.sub(r"^BOE-[A-Z]-", "", line) for line in unplaced)).encode()).hexdigest()[:8]
        first = sum(map(names, unplaced))
        gap = (
            f"{len(ids)} court ruling(s) or challenge(s) that BOE attaches to no provision (list {members}): look for {article or 'the provision'} in the list "
            f"at the end of this file{f', where the first {first} name that number,' if first else ''} and say what remains open"
        )
        gaps.append(gap)
        body += [f"### {len(unplaced)} that BOE attaches to no provision ({applicable.gap_id(gap)})", "", *(BOE_NOTE + line for line in unplaced), ""]
    return ([COURTS, "", *body] if body else []), gaps


def _boe_repealed_by(later: _Later) -> set[str]:
    return {r.id for r in later.refs if r.id.startswith("BOE-") and not r.court and re.search(r"DEROGA|SUPRIME", r.label, re.I)}


@dataclass
class _Rules:
    """The rules of the acts that decide a comparison, ready to print."""

    body: list[str] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    gaps: dict[str, bool] = field(default_factory=dict)  # True: a text could not be read
    notes: list[str] = field(default_factory=list)
    courts: list[_Courts] = field(default_factory=list)
    starts: dict[str, str] = field(default_factory=dict)  # act -> the day it began, where BOE gives one

    def add(self, act: str, title: str, passages: list[str], act_start: str = "") -> None:
        self.starts |= {act: act_start} if act_start else {}
        for heading in (p.partition("\n")[0] for p in passages):
            if "CHECK:" in heading or "no effective date" in heading:
                self.gaps[f"BOE's dates of a rule of {act} are uncertain, and another wording of it may apply: {heading.removeprefix('### ')}. Read it at https://www.boe.es/buscar/act.php?id={act}"] = False
        self.sources.append({"id": act, "rules": len(passages)})
        self.body += [f"## {act}: {title}", "", *(p + "\n" for p in passages)]
        if not passages:
            self.body += [NO_RULES, ""]

    def add_changing(self, acts: set[str], days: dict[str, str], article: str, names: re.Pattern[str] | None) -> None:
        """The rules of the acts that changed the provision, and the court references on those rules."""
        ordered = sorted(acts)

        def fetch(act: str) -> tuple[str, Any]:
            try:
                return act, (boe_rules(act, days.values(), names), _boe_later(act))
            except SystemExit:
                return act, None

        if len(ordered) > 1:
            with ThreadPoolExecutor(min(4, len(ordered))) as pool:
                fetched = list(pool.map(with_ctx(fetch), ordered))
        else:
            fetched = [fetch(act) for act in ordered]
        for act, got in fetched:
            if got is None:
                self.gaps[f"the transitional rules of {act} could not be read; look at https://www.boe.es/buscar/doc.php?id={act}"] = True
                self.sources.append({"id": act, "rules": None})
                continue
            (title, rules, listed, root), later = got
            self.add(act, title, [text for _, text in rules])
            self.notes += _only_listed(act, article, listed)
            self.add_courts(act, later, root, {bid for bid, _ in rules})

    def add_courts(self, act: str, later: _Later, root: Any | None, watched: set[str]) -> None:
        if not later.complete:
            self.gaps[f"BOE's list of later acts and judgments on {act} could not be read in full; look at https://www.boe.es/buscar/doc.php?id={act}"] = True
        self.courts.append(_boe_courts(act, later.refs, root, watched))
        for block in root.xpath("//*[local-name()='bloque'][@tipo='nota_inicial']") if root is not None else []:
            text, _ = boe._extract_boe_xml(etree.tostring(block), show_removed=True)
            if any(p.court_notes for p in read(text)):
                self.body += [text]


def _as_published(a: argparse.Namespace, days: dict[str, str]) -> Comparison:
    """Fallback for BOE acts without a consolidated text (new decrees, treaty ratifications, judgments)."""
    status_code, xml_bytes, _, url = cached_get(
        boe.BOE_DIARIO_XML,
        params={"id": a.id},
        headers={"Accept": "application/xml"},
        timeout=90.0,
        ttl_s=0,
        min_interval_s=0.3,
        tool=_law.TOOL,
    )
    if status_code == 404:
        die(f"BOE document not found: {a.id}", EXIT_NOT_FOUND, tool=_law.TOOL)
    if status_code != 200:
        die(f"BOE diario HTTP {status_code} for {a.id}", EXIT_UPSTREAM, tool=_law.TOOL)
    dmeta, full_text = boe._extract_boe_diario_xml(xml_bytes, a.id)
    later = _later_refs(boe._extract_boe_diario_analisis(xml_bytes, a.id)["referencias"]["posteriores"])
    status = {name: boe._boe_act_status(dmeta, day)[0] for name, day in days.items()}
    differs = False
    notes = ["BOE has no consolidated version of this act; original diario publication and BOE analysis references were checked."]
    if set(status.values()) != {"in_force"}:
        notes.append("the act as a whole: " + ", ".join(f"{s} on {n}" for n, s in status.items()))
    gaps: dict[str, bool] = {}
    changing: set[str] = set()
    for r in later.refs:
        if not r.court and _CHANGES_ACT.search(r.label):
            differs = True
            if r.id:
                changing.add(r.id)
            gaps[f"{r.id or 'a document BOE does not name'} on {a.id}: {r.effect}. Read it: BOE does not consolidate this act"] = False
        elif r.court is not False and re.search(r"NULIDAD|\bNUL[OA]S?\b|ANULA|INCONSTITUCIONAL|SUSPEN", r.effect, re.I):
            differs = True

    excerpt = full_text
    if a.article:
        parts = re.split(r"\n\n(?=(?:Art[ií]culo|Disposici[oó]n|CAP[IÍ]TULO|T[IÍ]TULO|ANEXO)\b)", full_text)
        wanted = boe._normalize_boe_title(a.article)
        matched = [
            p for p in parts
            if wanted and re.search(rf"(?:^|\b(?:art[ií]culo|disposici[oó]n)\s+){re.escape(wanted)}(?![\w\d])", boe._normalize_boe_title(p.splitlines()[0]))
        ]
        if not matched:
            die(f"no provision {a.article!r} found in {a.id}, which BOE does not consolidate: compare the whole act, without an article, and look for it there", EXIT_NOT_FOUND, tool=_law.TOOL)
        excerpt = "\n\n".join(matched)
    body: list[str] = [f"{SECTION}{day} ({name})" for name, day in sorted(days.items(), key=lambda kv: kv[1])]
    body += ["", f"### {a.id} [original diario publication; publicada {dmeta['fecha_publicacion'] or 'unknown'}; vigente desde {dmeta['fecha_vigencia'] or 'unknown'}]", "", excerpt.strip(), ""]

    rules = _Rules()
    names = _names([a.article or ""])
    own, listed = _boe_diario_rules_from_text(full_text, names)
    rules.add(a.id, dmeta["titulo"], _with_start(own, dmeta), dmeta.get("fecha_vigencia") or "")
    rules.notes += _only_listed(a.id, a.article or "one article", listed)
    rules.add_courts(a.id, later, None, set())
    doubts = _court_doubt(rules.courts[0], a.article)
    rules.add_changing(changing - {a.id}, days, a.article or "one article", names)
    printed, court_gaps = _court_section(rules.courts, a.article)
    body += [RULES, "", *rules.body, *printed]
    return Comparison(
        act=a.id,
        article=a.article,
        title=dmeta["titulo"] + (f", {a.article}" if a.article else ""),
        body=body,
        act_status=status,
        differs=differs,
        changing_acts=rules.sources,
        act_starts=rules.starts,
        gaps=gaps | rules.gaps | dict.fromkeys(court_gaps, False),
        source_url=url,
        citation_url=dmeta["url_eli"] or f"https://www.boe.es/diario_boe/txt.php?id={a.id}",
        notes=list(dict.fromkeys([*notes, *rules.notes])),
        doubts=doubts,
        own={"consolidated": False, **({"start_in_text": dmeta["start_in_text"]} if dmeta["start_in_text"] else {})},
    )


# BOE dates a wording by the start of the act that made it, and says in a note when the change itself starts later.
_TOLD_START = re.compile(rf"Téngase en cuenta que\b.{{0,400}}?\bentr(?:a|ará|an|arán) en vigor (?:(?:hasta )?(?:el|a partir del?)(?: día)? (?P<day>{_law.DAY})|cuando\b|hasta que\b|el día en que\b)", re.I)


def told_later(text: str, day: str) -> list[tuple[str, str]]:
    """(note, its date or "" for a condition) of each BOE note in a wording by which part of it was not in force yet on the day."""
    notes = [line.removeprefix(BOE_NOTE) for line in text.splitlines() if line.startswith(BOE_NOTE)]
    found = [(note, _law.dates_in(m["day"])[0] if m["day"] else "") for note in notes if (m := _TOLD_START.search(note))]
    return [(note, starts) for note, starts in found if not starts or starts > day]


def _start_of(root: Any) -> Any | None:
    """The final provision that says when the act starts, for a comparison that names no article: the last one that is headed so, or else says so."""
    final = [b for b in root.xpath("//*[local-name()='bloque']") if re.search("final", boe._normalize_boe_title(b.get("titulo") or ""))]
    said = {b.get("id"): applicable.plain(boe._extract_boe_xml(etree.tostring(b), show_removed=True)[0]) for b in final}
    headed = [b for b in final if re.search(r"entrada en vigor", said[b.get("id")].partition("\n")[0], re.I)]
    return next(reversed(headed or [b for b in final if re.search(r"\bentrar[áa]n? en vigor\b", said[b.get("id")], re.I)]), None)


def comparison(a: argparse.Namespace, days: dict[str, str]) -> Comparison:
    first, last = min(days.values()), max(days.values())
    meta_j, _, _ = boe._boe_json(f"/legislacion-consolidada/id/{a.id}/metadatos", ttl_s=0, allow_404=True)
    if meta_j is None:
        return _as_published(a, days)
    if a.block and a.article:
        die("Specify either --block or --article, not both", EXIT_USAGE, tool=_law.TOOL)
    raw_meta = meta_j.get("data") or {}
    meta = raw_meta[0] if isinstance(raw_meta, list) else raw_meta
    with ThreadPoolExecutor(3) as pool:
        f_xml = pool.submit(with_ctx(boe._boe_get), f"/legislacion-consolidada/id/{a.id}/texto", "application/xml", ttl_s=0)
        f_idx = pool.submit(with_ctx(boe._boe_index_blocks), a.id, ttl_s=_law.FRESH_S) if a.article else None
        f_later = pool.submit(with_ctx(_boe_later), a.id)
        xml, url, _ = f_xml.result()
        idx_blocks = f_idx.result() if f_idx is not None else None
        later = f_later.result()
    xml_key = ("boe_xml", len(xml or b""), hashlib.sha256(xml or b"").digest())
    root, versions, by_id, note = run_memo(
        xml_key,
        lambda: (
            (r := etree.fromstring(xml or b"<x/>")),
            boe._boe_versions(r),
            {b.get("id"): b for b in r.xpath("//*[local-name()='bloque']")},
            " ".join("".join(op[0].itertext()).split()) if (op := r.xpath("//*[local-name()='bloque'][@tipo='nota_inicial']")) else "",
        ),
    )
    article = a.block or a.article
    if not article:
        start = _start_of(root)
        if start is None:
            die(f"name an article of {a.id}: no final provision of this consolidated act says when it starts. `fazan law boe index {a.id}` lists its articles", EXIT_USAGE, tool=_law.TOOL)
        article = start.get("titulo")
        chosen = [{"id": start.get("id"), "titulo": article}]
    elif a.block:
        blk_node = by_id.get(a.block)
        if blk_node is None:
            die(f"{a.id} has no block {a.block!r}", EXIT_NOT_FOUND, tool=_law.TOOL)
        chosen = [{"id": a.block, "titulo": blk_node.get("titulo") or a.block}]
    else:
        chosen = boe._resolve_boe_articles(idx_blocks or [], a.article, a.id)

    body: list[str] = []
    gaps: dict[str, bool] = {}
    notes: list[str] = [] if a.block or a.article else ["no article was named, so only the provision on the start of the act was compared. For the words of another one, name it"]
    doubts: list[str] = []
    recent: set[str] = set()
    changing: set[str] = set()
    status = {name: boe._boe_act_status(meta, day, note)[0] for name, day in days.items()}
    differs = False
    if set(status.values()) != {"in_force"}:
        notes.append("the act as a whole: " + ", ".join(f"{s} on {n}" for n, s in status.items()))
    if "not_in_force" in status.values() or "unknown" in status.values():
        changing |= _boe_repealed_by(later)
    if (state := boe._boe_field_text(meta.get("estado_consolidacion"))) and state != "Finalizado":
        doubts.append(f"BOE marks its text of this act as out of date ({state}), so a newer wording can be missing")
        worked_in = {v.get("id_norma") for v in root.xpath("//*[local-name()='version']")}
        waiting = [r for r in later.refs if not r.court and _CHANGES_ACT.search(r.label) and r.id not in worked_in]
        named = _naming(article)
        gaps |= dict.fromkeys([
            f"BOE has not worked this change into its text{f', and it names the provision compared ({article})' if named(r.words) else ''}: {r.effect} ({r.id or 'no number given'}). Read it in the official gazette"
            for r in sorted(waiting, key=lambda r: not named(r.words))
        ] or ["BOE does not say which later act is missing in its text: search for changes to this act"], False)

    for blk in chosen:
        block = by_id.get(str(blk["id"]))
        if block is None:
            die(f"{a.id} has no text for {blk.get('titulo')}", EXIT_NOT_FOUND, tool=_law.TOOL)
        wordings: dict[str, list[str]] = {}  # with BOE's heading and notes: a judgment between two dates changes only those
        laws: set[str] = set()  # the words of the law alone
        known = False  # whether a wording was in force on any of the dates
        for name, day in sorted(days.items(), key=lambda kv: kv[1]):
            text, counts = boe._extract_boe_xml(
                etree.tostring(block),
                as_of=day,
                show_removed=True,
                act_note="" if status[name] == "in_force" else boe._boe_act_status(meta, day, note)[1],
                act_versions=versions,
            )
            if counts["removed"]:
                differs = True  # the article itself is gone on that day: its last wording is not the law then
            if counts["undated"]:
                gaps[f"{blk.get('titulo')}: BOE's dates are uncertain on {name}; see the heading"] = True
            started = counts["included"] or counts["removed"] or counts["undated"]
            known = known or bool(started)
            if started and not re.search(r"[^\W\d_]", applicable.plain(text)):
                gaps[f"{blk.get('titulo')}: BOE gives no readable words for {name}, perhaps only a picture; read it at https://www.boe.es/buscar/act.php?id={a.id}"] = True
            for told, starts in told_later(text, day):
                gaps[f"{blk.get('titulo')}: BOE prints this wording for {name}, but its own note says that part of it starts {f'on {starts}' if starts else 'on a condition'}: {told}"] = False
                differs = differs or bool(starts)
                changing |= set(re.findall(r"BOE-A-\d{4}-\d+", told) or re.findall(r"^### .*\bnorma (BOE-A-\d{4}-\d+)", text, re.M))
            laws.add(f"{counts['skipped']}|{counts['removed']}|{applicable.plain(text)}")
            wordings.setdefault(text, []).append(f"{day} ({name})")
        differs = differs or len(laws) > 1 or not known
        if not known:
            doubts.append(f"{blk.get('titulo')} was not in force on any of these dates: BOE's first wording starts later")
        if block.xpath(".//*[local-name()='img']"):
            doubts.append(f"{blk.get('titulo')} holds a picture that is not read here, such as a table or a formula: look at https://www.boe.es/buscar/act.php?id={a.id}")
        if any(line.startswith("### ") and ANNULLED in line for text in wordings for line in text.splitlines()):
            doubts.append(f"a court annulled or limited part of {blk.get('titulo')}, and BOE still prints the words")
        written = max((v for v in block.xpath("./*[local-name()='version']") if (v.get("fecha_vigencia") or "9") <= first), key=lambda v: (v.get("fecha_publicacion") or "", v.get("fecha_vigencia")), default=None)  # as BOE stacks them
        if written is not None and written.get("id_norma") and int(written.get("fecha_vigencia")) > int(first) - applicable.RECENT:
            recent.add(written.get("id_norma"))
            notes.append(
                f"{blk.get('titulo')}: the words of {_law._iso_date(first)} are recent: in force since {_law._iso_date(written.get('fecha_vigencia'))}, written by {written.get('id_norma')}. "
                "If something before that day can decide the case (an offence, a contract, an application), add its date and compare again"
            )
        for text, names in wordings.items():
            for when in names:
                body.append(f"{SECTION}{when}")
            body += ["", text]
        for v in block.xpath("./*[local-name()='version']"):
            if first < (v.get("fecha_vigencia") or "") and (v.get("fecha_vigencia") or "") <= last and v.get("id_norma"):
                changing.add(v.get("id_norma"))
            elif (v.get("fecha_vigencia") or "") > last:
                notes.append(f"{blk.get('titulo')}: a new wording starts on {v.get('fecha_vigencia')} ({v.get('id_norma')})")
        if block.get("fecha_caducidad"):
            changing |= _boe_repealed_by(later)
    rules = _Rules()
    # The act's own rules always count: an article can stand unchanged and still apply only from a later day.
    compared = {str(blk["id"]) for blk in chosen}
    # BOE can write the number of an article in words in its title; the one asked for is then a number.
    names = _names(str(blk.get("titulo") or "") for blk in chosen) or _names((article or "").split(","))
    own, listed = _boe_rule_blocks(root, days.values(), names, compared)
    rules.add(a.id, meta.get("titulo") or a.id, [text for _, text in own], meta.get("fecha_vigencia") or "")
    rules.notes += _only_listed(a.id, article, listed)
    rules.add_courts(a.id, later, root, compared | {bid for bid, _ in own})
    rulings = rules.courts[0].keys
    doubts += _court_doubt(rules.courts[0], article)
    rules.add_changing({act for act in changing | recent if act and act != a.id and doc_key(act) not in rulings}, days, article, names)
    printed, court_gaps = _court_section(rules.courts, article)
    body += [RULES, "", *rules.body, *printed]
    return Comparison(
        act=a.id,
        article=article,
        title=f"{meta.get('titulo') or a.id}, {article}",
        body=body,
        act_status=status,
        differs=differs,
        changing_acts=rules.sources,
        act_starts=rules.starts,
        gaps=gaps | rules.gaps | dict.fromkeys(court_gaps, False),
        source_url=url,
        citation_url=meta.get("url_eli") or f"https://www.boe.es/buscar/act.php?id={a.id}",
        notes=list(dict.fromkeys([*notes, *rules.notes])),
        doubts=doubts,
        recent=sorted(recent),
    )


def add_parser(sub: Any) -> None:
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the transitional rules", comparison)
    p.add_argument("id", help="BOE ID, e.g. BOE-A-1995-25444")
    p.add_argument("--article", action=Once, help="Article number, title, or short block alias (e.g. 248, dt5, df7; optional for non-consolidated diario acts)")
    p.add_argument("--block", action=Once, help="Exact BOE block ID, e.g. a248 or df-7")
