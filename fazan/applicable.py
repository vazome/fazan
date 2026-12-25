"""Which wording applied to a case: `fazan law boe applicable` and `fazan law eu applicable`.

Code compares the wording on every dated event of a case and collects the transitional provisions of the acts that
changed it. It never picks the governing event: the official passage it prints says which one counts.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import hashlib
import re
from typing import Any, Callable, Iterable

from lxml import etree

from fazan import _law, boe, eu, eu_articles
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, cached_get, die, info, now_iso, run_memo, safe_filename, with_ctx, write_artifact
from fazan.passages import ANNULLED, BOE_NOTE, COURTS, EDITION, FULL_TEXT, NO_RULES, RULES, SECTION, is_note, judgments, read, rulings
from fazan.stored import jurisdiction, official

_DEFERRED_DELAY = re.compile(
    r"(?:efectos|aplicable|de aplicación|exigible)[^.]{0,160}\b(?:a los|al|tras|expiraci[oó]n|transcurrid\w+|cabo de)\b[^.]{0,40}\b(?:mes|meses|años?)\b"
    r"|(?:shall apply|take effect)[^.]{0,160}\b(?:months?|years?) (?:after|from|following)\b"
    r"|(?:s'applique|applicable)[^.]{0,160}\b(?:mois|ans?) après\b",
    re.I,
)
_ENTRY_DELAY = re.compile(
    r"(?:en vigor)[^.]{0,160}\b(?:a los|al|tras|expiraci[oó]n|transcurrid\w+|cabo de)\b[^.]{0,40}\b(?:mes|meses|años?)\b"
    r"|(?:into force)[^.]{0,160}\b(?:months?|years?) (?:after|from|following)\b"
    r"|(?:en vigueur)[^.]{0,160}\b(?:mois|ans?) après\b",
    re.I,
)
_PARTIAL_ENTRY = re.compile(r"\b(?:no obstante|salvo|excepto|art[ií]culos?|cap[ií]tulos?|disposici[oó]n(?:es)?|apartados?|p[aá]rrafos?|however|except|articles?|chapters?|sections?)\b", re.I)
RECENT = 30000  # three years, for YYYYMMDD: an amendment that young can hold a rule that still sends a case to the older words
MAX_PRINTED = 15000  # characters: a longer corrigendum is not printed, and a longer article comes after the others
# A date by which the Commission has to report or evaluate says nothing on which law governs a case.
REPORTING = re.compile(r"\b(?:Commission shall|Comisión (?:presentará|evaluará|elaborará|llevará|examinará|informará)|Commission (?:présente|évalue|procède|établit))\b")


def parse_events(values: list[str]) -> dict[str, str]:
    events: dict[str, str] = {}
    for value in values:
        name, sep, day = value.partition("=")
        name = name.strip()
        if name == "today":
            die("--event today is not needed: today is always compared", EXIT_USAGE, tool=_law.TOOL)
        if not sep or not re.fullmatch(r"[\w-]+", name):
            die(f"--event must be name=YYYY-MM-DD, such as application=2025-03-01, got {value!r}", EXIT_USAGE, tool=_law.TOOL)
        if name in events:
            die(f"--event {name} is given twice", EXIT_USAGE, tool=_law.TOOL)
        events[name] = _law._check_date8(day, f"--event {name}") or ""
    return events


def _rule_dates(passage: str) -> list[str]:
    """The dates in a rule, without those by which the Commission has to report."""
    # A full stop does not always end a sentence, but a date in the next one is then only read together with it.
    return _law.dates_in(" ".join(s for s in re.split(r"(?<=[.;])\s+", " ".join(passage.split())) if not REPORTING.search(s)))


# The gap of a comparison that needs a choice when no act read gives a rule to choose by: an answer then tells it instead of quoting one.
NO_RULE = "the wording or the status is not the same on every date, and no rule in the acts read says which cases it covers. Say in the answer which date you take and why"


def gap_id(text: str) -> str:
    """The name under which an answer says how a gap was closed or told."""
    return "gap-" + hashlib.sha256(text.encode()).hexdigest()[:6]


def _starts_later(passages: list[str], first: str, act_start: str) -> bool:
    """Whether a rule names a date after the first event, or a delay that may still have been running then."""
    if any(first < d for p in passages for d in _rule_dates(p)):
        return True
    # shortcut: a deferred-efficacy delay without a date counts for five years after the act began.
    # General entry-into-force delays ("entrará en vigor a los seis meses") are already reflected in act_start
    # once first >= act_start, unless the sentence carves out a specific provision/exception.
    young = bool(act_start) and int(first[:4]) - int(act_start[:4]) <= 5
    if not young:
        return False
    for p in passages:
        flat = " ".join(p.split())
        if _DEFERRED_DELAY.search(flat):
            return True
        if _ENTRY_DELAY.search(flat):
            if first < act_start:
                return True
            for sent in re.split(r"(?<=[.;])\s+", flat):
                if _ENTRY_DELAY.search(sent) and _PARTIAL_ENTRY.search(sent):
                    return True
    return False


def _plain(text: str) -> str:
    """A wording without its headings and editor's notes, to compare two dates."""
    return "\n".join(line for line in text.splitlines() if not (line.startswith("#") or is_note(line))).strip()


def _save(a: argparse.Namespace, act: str, title: str, days: dict[str, str], body: list[str], extra: dict[str, Any], source_url: str, citation_url: str) -> None:
    results = {
        "choose": "the act is not in force on every date, its wording differs, or a rule below sets a later date. Read the rules, decide which event governs, and quote the rule.",
        "same": "the same wording at every date, and no rule found that starts between them. This does not say that the act applied.",
        "incomplete": "NOT KNOWN: something needed for the comparison could not be read. Close the gaps below first; this is not `same`.",
    }
    listed = ", ".join(f"{name} {day}" for name, day in days.items())
    if extra["decision"] == "choose" and not extra["rules_found"]:
        extra = {**extra, "gaps": [*extra["gaps"], NO_RULE]}
    head = [
        f"# Which law applied: {title}",
        "",
        f"- **Act:** `{act}`",
        f"- **Dates compared:** {listed}",
        f"- **Result:** {results[extra['decision']]}",
        *(f"- **Doubt:** {d}" for d in extra.get("doubts") or []),
        *(f"- **Note:** {n}" for n in extra["notes"]),
        *(f"- **GAP {gap_id(g)}:** {g}" for g in extra["gaps"]),
        "",
        "---",
        "",
    ]
    key = hashlib.sha256(repr((sorted(days.items()), a.article, getattr(a, "lang", "").upper())).encode()).hexdigest()[:8]
    for gap in extra["gaps"]:
        info(f"WARNING: {act}: {gap_id(gap)}: {gap}", tool=_law.TOOL)
    write_artifact(
        a.out,
        safe_filename(f"{act}_applicable_{key}.md"),
        "\n".join(head + body) + "\n",
        kind="comparison",
        source_url=source_url,
        retrieved_at=now_iso(),
        citation_url=citation_url,
        version_or_as_of="applicable",
        extra={"id": act, "jurisdiction": jurisdiction({"id": act}), "official": official({"source_url": source_url}), "article": a.article, "today": days["today"], "edition": EDITION, **extra},
    )


# ---------------- BOE ----------------


# What a final provision says when it sets a start: "entrará en vigor", "con efectos de 1 de enero de 2014", "será aplicable a partir del".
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
            if _plain(text) in printed or not counts["included"]:
                continue
            printed.add(_plain(text))
            wordings.append(text.strip())
            kinds.add(_is_rule(title, _plain(text), names, bid in compared))
        # What is a rule in one wording is printed in all: "(Anulada)" alone says that a court annulled the others.
        if True in kinds:
            keep += [(bid, text) for text in wordings]
        elif None in kinds:
            listed.append(f"`{bid}` {_plain(wordings[0]).partition(chr(10))[0][:80]}")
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
        body += [f"### {len(unplaced)} that BOE attaches to no provision ({gap_id(gap)})", "", *(BOE_NOTE + line for line in unplaced), ""]
    return ([COURTS, "", *body] if body else []), gaps


def _boe_repealed_by(later: _Later) -> set[str]:
    return {r.id for r in later.refs if r.id.startswith("BOE-") and not r.court and re.search(r"DEROGA|SUPRIME", r.label, re.I)}


@dataclass
class _Rules:
    """The rules of the acts that decide a comparison, ready to print."""

    body: list[str] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    courts: list[_Courts] = field(default_factory=list)
    later_start: bool = False
    complete: bool = True

    def add(self, act: str, title: str, passages: list[str], first: str, act_start: str = "") -> None:
        self.later_start = self.later_start or _starts_later(passages, first, act_start)
        for heading in (p.partition("\n")[0] for p in passages):
            if "CHECK:" in heading or "no effective date" in heading:
                self.gaps.append(f"BOE's dates of a rule of {act} are uncertain, and another wording of it may apply: {heading.removeprefix('### ')}. Read it at https://www.boe.es/buscar/act.php?id={act}")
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
                self.gaps.append(f"the transitional rules of {act} could not be read; look at https://www.boe.es/buscar/doc.php?id={act}")
                self.sources.append({"id": act, "rules": None})
                self.complete = False
                continue
            (title, rules, listed, root), later = got
            self.add(act, title, [text for _, text in rules], min(days.values()))
            self.notes += _only_listed(act, article, listed)
            self.add_courts(act, later, root, {bid for bid, _ in rules})

    def add_courts(self, act: str, later: _Later, root: Any | None, watched: set[str]) -> None:
        if not later.complete:
            self.gaps.append(f"BOE's list of later acts and judgments on {act} could not be read in full; look at https://www.boe.es/buscar/doc.php?id={act}")
            self.complete = False
        self.courts.append(_boe_courts(act, later.refs, root, watched))
        for block in root.xpath("//*[local-name()='bloque'][@tipo='nota_inicial']") if root is not None else []:
            text, _ = boe._extract_boe_xml(etree.tostring(block), show_removed=True)
            if any(p.court_notes for p in read(text)):
                self.body += [text]


def _boe_applicable_diario(a: argparse.Namespace, events: dict[str, str], days: dict[str, str]) -> None:
    """Fallback for BOE acts without a consolidated text (new decrees, treaty ratifications, judgments)."""
    first = min(days.values())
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
    differs = set(status.values()) != {"in_force"}
    notes = ["BOE has no consolidated version of this act; original diario publication and BOE analysis references were checked."]
    if differs:
        notes.append("the act as a whole: " + ", ".join(f"{s} on {n}" for n, s in status.items()))
    gaps: list[str] = []
    changing: set[str] = set()
    for r in later.refs:
        if not r.court and _CHANGES_ACT.search(r.label):
            differs = True
            if r.id:
                changing.add(r.id)
            gaps.append(f"{r.id or 'a document BOE does not name'} on {a.id}: {r.effect}. Read it: BOE does not consolidate this act")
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
    rules.add(a.id, dmeta["titulo"], _with_start(own, dmeta), first, dmeta.get("fecha_vigencia") or "")
    rules.notes += _only_listed(a.id, a.article or "one article", listed)
    rules.add_courts(a.id, later, None, set())
    doubts = _court_doubt(rules.courts[0], a.article)
    rules.add_changing(changing - {a.id}, days, a.article or "one article", names)
    printed, court_gaps = _court_section(rules.courts, a.article)
    gaps += rules.gaps + court_gaps
    differs = differs or rules.later_start
    body += [RULES, "", *rules.body, *printed]
    _save(
        a,
        a.id,
        f"{dmeta['titulo']}" + (f", {a.article}" if a.article else ""),
        days,
        body,
        {
            "events": events,
            "consolidated": False,
            **({"start_in_text": dmeta["start_in_text"]} if dmeta["start_in_text"] else {}),
            "act_status": status,
            "decision": "incomplete" if not rules.complete else "choose" if differs else "same",
            "notes": list(dict.fromkeys([*notes, *rules.notes])),
            "doubts": doubts,
            "rules_found": sum(s["rules"] or 0 for s in rules.sources),
            "changing_acts": rules.sources,
            "gaps": list(dict.fromkeys(gaps)),
        },
        url,
        dmeta["url_eli"] or f"https://www.boe.es/diario_boe/txt.php?id={a.id}",
    )


# BOE dates a wording by the start of the act that made it, and says in a note when the change itself starts later.
_TOLD_START = re.compile(rf"Téngase en cuenta que\b.{{0,400}}?\bentr(?:a|ará|an|arán) en vigor (?:(?:hasta )?(?:el|a partir del?)(?: día)? (?P<day>{_law.DAY})|cuando\b|hasta que\b|el día en que\b)", re.I)


def _told_later(text: str, day: str) -> list[tuple[str, str]]:
    """(note, its date or "" for a condition) of each BOE note in a wording by which part of it was not in force yet on the day."""
    notes = [line.removeprefix(BOE_NOTE) for line in text.splitlines() if line.startswith(BOE_NOTE)]
    found = [(note, _law.dates_in(m["day"])[0] if m["day"] else "") for note in notes if (m := _TOLD_START.search(note))]
    return [(note, starts) for note, starts in found if not starts or starts > day]


def cmd_boe_applicable(a: argparse.Namespace) -> None:
    events = parse_events(a.event)
    days = {**events, "today": _law._today8()}
    first, last = min(days.values()), max(days.values())
    meta_j, _, _ = boe._boe_json(f"/legislacion-consolidada/id/{a.id}/metadatos", ttl_s=0, allow_404=True)
    if meta_j is None:
        return _boe_applicable_diario(a, events, days)
    if a.block and a.article:
        die("Specify either --block or --article, not both", EXIT_USAGE, tool=_law.TOOL)
    if not a.article and not a.block:
        die(f"{a.id} is a consolidated BOE act: specify --article or --block", EXIT_USAGE, tool=_law.TOOL)
    raw_meta = meta_j.get("data") or {}
    meta = raw_meta[0] if isinstance(raw_meta, list) else raw_meta
    with ThreadPoolExecutor(3) as pool:
        f_xml = pool.submit(with_ctx(boe._boe_get), f"/legislacion-consolidada/id/{a.id}/texto", "application/xml", ttl_s=0)
        f_idx = pool.submit(with_ctx(boe._boe_index_blocks), a.id, ttl_s=_law.FRESH_S) if not a.block else None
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
    if a.block:
        blk_node = by_id.get(a.block)
        if blk_node is None:
            die(f"{a.id} has no block {a.block!r}", EXIT_NOT_FOUND, tool=_law.TOOL)
        chosen = [{"id": a.block, "titulo": blk_node.get("titulo") or a.block}]
        a.article = a.block
    else:
        chosen = boe._resolve_boe_articles(idx_blocks or [], a.article, a.id)

    body: list[str] = []
    gaps: list[str] = []
    notes: list[str] = []
    doubts: list[str] = []  # the words printed may not be the law, however equal they are
    recent: set[str] = set()  # acts that wrote the words of the first date shortly before it
    complete = True
    changing: set[str] = set()
    status = {name: boe._boe_act_status(meta, day, note)[0] for name, day in days.items()}
    # A repealed act can still govern an old case, and its successor a new one: never "same".
    differs = set(status.values()) != {"in_force"}
    if differs:
        notes.append("the act as a whole: " + ", ".join(f"{s} on {n}" for n, s in status.items()))
    if "not_in_force" in status.values() or "unknown" in status.values():
        changing |= _boe_repealed_by(later)
    if (state := boe._boe_field_text(meta.get("estado_consolidacion"))) and state != "Finalizado":
        doubts.append(f"BOE marks its text of this act as out of date ({state}), so a newer wording can be missing")
        worked_in = {v.get("id_norma") for v in root.xpath("//*[local-name()='version']")}
        waiting = [r for r in later.refs if not r.court and _CHANGES_ACT.search(r.label) and r.id not in worked_in]
        named = _naming(a.article)
        gaps += [
            f"BOE has not worked this change into its text{f', and it names the provision compared ({a.article})' if named(r.words) else ''}: {r.effect} ({r.id or 'no number given'}). Read it in the official gazette"
            for r in sorted(waiting, key=lambda r: not named(r.words))
        ] or ["BOE does not say which later act is missing in its text: search for changes to this act"]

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
                gaps.append(f"{blk.get('titulo')}: BOE's dates are uncertain on {name}; see the heading")
                complete = False
            started = counts["included"] or counts["removed"] or counts["undated"]
            known = known or bool(started)
            if started and not re.search(r"[^\W\d_]", _plain(text)):
                gaps.append(f"{blk.get('titulo')}: BOE gives no readable words for {name}, perhaps only a picture; read it at https://www.boe.es/buscar/act.php?id={a.id}")
                complete = False
            for told, starts in _told_later(text, day):
                gaps.append(f"{blk.get('titulo')}: BOE prints this wording for {name}, but its own note says that part of it starts {f'on {starts}' if starts else 'on a condition'}: {told}")
                differs = differs or bool(starts)
                changing |= set(re.findall(r"BOE-A-\d{4}-\d+", told) or re.findall(r"^### .*\bnorma (BOE-A-\d{4}-\d+)", text, re.M))
            laws.add(f"{counts['skipped']}|{counts['removed']}|{_plain(text)}")
            wordings.setdefault(text, []).append(f"{day} ({name})")
        differs = differs or len(laws) > 1 or not known
        if not known:
            doubts.append(f"{blk.get('titulo')} was not in force on any of these dates: BOE's first wording starts later")
        if block.xpath(".//*[local-name()='img']"):
            doubts.append(f"{blk.get('titulo')} holds a picture that is not read here, such as a table or a formula: look at https://www.boe.es/buscar/act.php?id={a.id}")
        if any(line.startswith("### ") and ANNULLED in line for text in wordings for line in text.splitlines()):
            doubts.append(f"a court annulled or limited part of {blk.get('titulo')}, and BOE still prints the words")
        written = max((v for v in block.xpath("./*[local-name()='version']") if (v.get("fecha_vigencia") or "9") <= first), key=lambda v: (v.get("fecha_publicacion") or "", v.get("fecha_vigencia")), default=None)  # as BOE stacks them
        if written is not None and written.get("id_norma") and int(written.get("fecha_vigencia")) > int(first) - RECENT:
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
    names = _names(str(blk.get("titulo") or "") for blk in chosen) or _names((a.article or "").split(","))
    own, listed = _boe_rule_blocks(root, days.values(), names, compared)
    rules.add(a.id, meta.get("titulo") or a.id, [text for _, text in own], first, meta.get("fecha_vigencia") or "")
    rules.notes += _only_listed(a.id, a.article, listed)
    rules.add_courts(a.id, later, root, compared | {bid for bid, _ in own})
    rulings = rules.courts[0].keys
    doubts += _court_doubt(rules.courts[0], a.article)
    rules.add_changing({act for act in changing | recent if act and act != a.id and doc_key(act) not in rulings}, days, a.article, names)
    printed, court_gaps = _court_section(rules.courts, a.article)
    gaps += rules.gaps + court_gaps
    complete = complete and rules.complete
    differs = differs or rules.later_start
    body += [RULES, "", *rules.body, *printed]
    _save(
        a,
        a.id,
        f"{meta.get('titulo') or a.id}, {a.article}",
        days,
        body,
        {"events": events, "act_status": status, "decision": "incomplete" if not complete else "choose" if differs else "same", "notes": list(dict.fromkeys([*notes, *rules.notes])), "doubts": doubts, "recent": sorted(recent), "rules_found": sum(s["rules"] or 0 for s in rules.sources), "changing_acts": rules.sources, "gaps": list(dict.fromkeys(gaps))},
        url,
        meta.get("url_eli") or f"https://www.boe.es/buscar/act.php?id={a.id}",
    )


# ---------------- EU ----------------


def _eu_changing_acts(celex: str, first: str) -> list[dict[str, str]]:
    """Acts that repeal this one, and those that amend it from the first event on. An amendment of the three years
    before is marked `earlier`: it was in force, but may say that it applies later."""
    q = eu._SPARQL_PREFIXES + f"""SELECT DISTINCT ?c ?p ?entry WHERE {{
  ?w cdm:resource_legal_id_celex {eu._celex_literal(celex)} .
  VALUES ?p {{ cdm:resource_legal_repeals_resource_legal cdm:resource_legal_implicitly_repeals_resource_legal cdm:resource_legal_amends_resource_legal }}
  ?o ?p ?w ; cdm:resource_legal_id_celex ?c .
  OPTIONAL {{ ?o cdm:resource_legal_date_entry-into-force ?entry }}
}} LIMIT 500"""
    latest: dict[str, dict[str, str]] = {}
    for r in eu._cellar_sparql(q, ttl_s=_law.FRESH_S)[1]:
        if "R(" in r["c"]:
            continue
        old = latest.get(r["c"])
        if not old or r.get("entry", "") > old.get("entry", ""):
            latest[r["c"]] = r
    kept = []
    for _, r in sorted(latest.items()):
        entry = r.get("entry", "").replace("-", "")[:8]
        if "repeals" in r["p"] or not entry or entry > first:
            kept.append(r)
        elif int(entry) > int(first) - RECENT:
            kept.append({**r, "earlier": "yes"})
    return kept


def _rules_in(text: str, version: str, base: str, dated: str, lang: str, changing: bool) -> tuple[dict[str, str], list[str], list[str] | None]:
    """(the articles of `eu_articles.rule_articles`, numbers of those that only the English text has, those in English: None when that could not be read).

    The patterns know English best and articles have the same numbers in every language, so what is a rule there is one
    here."""
    found = eu_articles.rule_articles(text, changing=changing)
    english = eu._eu_text(version, base, dated, "ENG") if lang != "ENG" else None
    if english is None and lang != "ENG" and version != base and eu._eu_amended(base, dated) is False:
        english = eu._eu_text(base, base, "", "ENG")  # not amended by then: consolidated only for a corrigendum to other languages
    if not english:
        return found, [], [] if lang == "ENG" else None
    there = eu_articles.rule_articles(english, changing=changing)
    articles = eu_articles.own_articles(text) if changing else eu_articles.articles(text)
    named = eu_articles.in_english(articles, eu_articles.own_articles(english) if changing else eu_articles.articles(english))
    wanted = {*found, *(named[n] for n in there if n in named)}
    return {n: article for n, article in articles.items() if n in wanted}, [n for n in there if n not in named], list(there.values())


def _printed(version: str, number: str, article: str, when: str = "") -> str:
    """A rule as it is saved, always in full: what looks like an amendment can hold the sentence that decides."""
    mark = [when] if when else []
    if len(article) > MAX_PRINTED:
        mark.append(f"{len(article)} characters: search it for dates")
    return f"### {version} Article {number}{f' [{"; ".join(mark)}]' if mark else ''}\n{article}"


def _eu_rules(celex: str, lang: str, *, days: Iterable[str] = (), changing: bool = False) -> tuple[list[str], dict[str, bool], list[str]]:
    """(passages, gaps, the same rules in English): final provisions as they stand today, any different wording of them on each of the days, and corrigenda.

    A gap is True when a text could not be read, which leaves the comparison incomplete."""
    gaps: dict[str, bool] = {}
    versions = eu._eu_wordings(celex, lang)

    def read(iso: str) -> tuple[str | None, str, str]:
        """(text, number, date) of the version of that day, or of the nearest older one that can be read."""
        for version in eu._eu_versions_until(versions, iso):
            text = eu._eu_text(version["cons_celex"], celex, version["date"][:10], lang)
            if text is not None:
                return text, version["cons_celex"], version["date"][:10]
        return eu._eu_text(celex, celex, "", lang), celex, ""

    # CELLAR can list a first consolidation that only repeats the act: without amendments, the act itself says the same.
    today = _law._iso_date(_law._today8())
    wanted = (eu._eu_versions_until(versions, today) or [None])[0]
    text, shown, consolidated_on = read(today)
    if text is not None and shown != (wanted["cons_celex"] if wanted else "") and (consolidated_on or eu._eu_amended(celex, wanted["date"][:10] if wanted else "") is not False):
        gaps[
            f"the rules of {celex} are printed as {f'they stood in {shown}' if consolidated_on else 'first published'}; later amendments to them may be missing"
            + (f", because {wanted['cons_celex']} could not be read in {lang}" if wanted else "")
        ] = bool(wanted)
    if text is None:
        return [], {f"no readable {lang} text of {celex}; read its final provisions by hand": True}, []
    in_english: list[str] = []
    printed: dict[str, dict[str, str]] = {}

    def rules(words: str, version: str, dated: str) -> None:
        printed[version], lost, english = _rules_in(words, version, celex, dated, lang, changing)
        in_english.extend(english or [])
        if english is None:
            gaps[f"the English text of {version} could not be read: a rule that its {lang} words do not give away may be missing, look through its final articles"] = False
        if lost:
            gaps[f"Article {', '.join(lost)} of {version} says when it applies, but only its English text could be read: compare with --lang ENG"] = True

    rules(text, shown, consolidated_on)
    keep = [_printed(shown, number, article) for number, article in printed[shown].items()]
    # A later consolidation can have changed or removed the rule that governed on the day of an event.
    asked = {(wanted or {}).get("cons_celex", celex)}
    for iso in sorted({_law._iso_date(d) for d in days if d}):
        target = (eu._eu_versions_until(versions, iso) or [None])[0]
        name = target["cons_celex"] if target else celex
        if name in asked or not target and not consolidated_on:
            continue
        asked.add(name)
        old, old_shown, old_date = read(iso)
        if old is None:
            gaps[f"the rules of {celex} as they stood on {iso} ({name}) could not be read in {lang}"] = True
            continue
        older = old_shown != name and (old_date or eu._eu_amended(celex, target["date"][:10] if target else "") is not False)
        if older:
            gaps[
                f"historical transitional wording for {celex} as of {iso} ({name}) could not be read in {lang}; "
                f"showing older fallback {old_shown} ({old_date or 'as first published'}) instead"
            ] = True
        if old_shown in printed:
            continue
        label = "as first published" if target is None else f"earlier wording as of {iso}" if not older else f"older fallback wording ({old_date or old_shown}, NOT {iso})"
        rules(old, old_shown, old_date)
        for number, article in printed[old_shown].items():
            if not any(number in other and _plain(article) == _plain(other[number]) for v, other in printed.items() if v != old_shown):
                keep.append(_printed(old_shown, number, article, label))
    if not keep:
        gaps[f"no transitional or application article recognised in {celex}; read its final provisions by hand"] = False
    corrigenda = eu._eu_corrigenda(celex, consolidated_on, text)
    if corrigenda is None:
        gaps[f"the search for corrigenda to {celex} failed"] = False
    for c in corrigenda or []:
        if c["listed_in_text"] or (c["langs"] and lang not in c["langs"]):
            continue
        fixed = eu._eu_text(c["celex"], c["celex"], c["date"] or "", lang)
        if fixed is None:
            gaps[f"corrigendum {c['celex']} exists but its {lang} text could not be read"] = True
        elif len(fixed) > MAX_PRINTED:
            gaps[f"corrigendum {c['celex']} is long and not printed here: law eu text \"{c['celex']}\""] = False
        else:
            keep.append(eu.corrigendum_block(c, fixed))
    return sorted(keep, key=lambda text: len(text) > MAX_PRINTED), gaps, in_english


def cmd_eu_applicable(a: argparse.Namespace) -> None:
    events = parse_events(a.event)
    lang = a.lang.upper()
    celex = a.celex.strip()
    if lang not in eu_articles.LANGS:
        die(f"articles and dates are only recognised in {', '.join(eu_articles.LANGS)}, not in {lang}: compare in one of these, and read the other with `fazan law eu text`", EXIT_USAGE, tool=_law.TOOL)
    if not re.fullmatch(r"[234]\d{4}[A-Z]{1,2}\d{4}(\(\d+\))?", celex):
        die(f"{a.celex!r} is not the CELEX number of a published EU act, such as 32019L0771", EXIT_USAGE, tool=_law.TOOL)
    days = {**events, "today": _law._today8()}
    first = min(days.values())
    versions = eu._eu_wordings(celex, lang)
    gaps: dict[str, bool] = {}  # True: a text could not be read
    notes: list[str] = []
    body: list[str] = []
    act_start = ""
    seen: dict[str, list[str]] = {}
    statuses: dict[str, str] = {}
    doubts: list[str] = []
    status_by_iso: dict[str, tuple[str, str, str]] = {}
    for name, day in sorted(days.items(), key=lambda kv: kv[1]):
        iso = _law._iso_date(day)
        if iso not in status_by_iso:
            status_by_iso[iso] = eu._eu_act_status(celex, iso)
        status, text, published = status_by_iso[iso]
        if not published:
            gaps[f"CELLAR gives no publication date for {celex}; check the number"] = False
        act_start = published.replace("-", "")
        statuses[name] = "not_published" if published and published > iso else status
        if statuses[name] != "in_force":
            notes.append(f"on {name} ({iso}): " + (f"{celex} was not published yet" if statuses[name] == "not_published" else text))
        until = eu._eu_versions_until(versions, iso)
        seen.setdefault(until[0]["cons_celex"] if until else celex, []).append(f"{day} ({name})")

    wordings: set[str] = set()
    for version, names in seen.items():
        dated = re.search(r"-(\d{8})$", version)
        text = eu._eu_text(version, celex, _law._iso_date(dated[1]) if dated else "", lang)
        if text is None and dated:
            if eu._eu_amended(celex, _law._iso_date(dated[1])) is not False:
                gaps[f"{version} has no readable {lang} text; the act as first published is compared instead, without later amendments"] = True
            version, dated = celex, None
            text = eu._eu_text(celex, celex, "", lang)
        page = eu._eu_page(version, celex, _law._iso_date(dated[1]), lang) if dated else None
        if page is not None and eu._eu_identity(version, celex, _law._iso_date(dated[1]), page) != "confirmed":
            doubts.append(f"the page of {version} does not say clearly that it is this version: look at its title and date")
        if text is None and not a.article:
            gaps[f"{version} has no readable {lang} text; read it by hand"] = True
        article = eu_articles.articles(text or "").get(eu_articles.article_name(a.article)) if a.article else None
        body += [f"{SECTION}{when}" for when in names]
        label = f"### {version}" + (f" Article {a.article}" if a.article else "") + (f" [consolidated {dated[1]}]" if dated else " [as first published]")
        if a.article and article is None:
            gaps[f"Article {a.article} of {version} could not be read in {lang}; compare it by hand"] = True
        wordings.add(_plain(article) if article else version)
        body += ["", label, article or f"{FULL_TEXT} \"{version}\" --lang {lang}", ""]

    changing = _eu_changing_acts(celex, first)
    newest = max((v["date"] for v in versions if v.get("date")), default="")
    for r in changing:
        if "amends" in r.get("p", "") and newest < r.get("entry", "")[:10] <= _law._iso_date(_law._today8()):
            gaps[f"{r['c']} amended this act on {r['entry'][:10]} and no consolidated text holds that yet: read it"] = False
    if not versions and (unmerged := eu._eu_amending(celex, _law._iso_date(max(days.values())))):
        gaps[f"CELLAR has no consolidated text of {celex}, so the wording shown is the first one, without what these acts changed: {', '.join(unmerged)}. Quote the act that made the change"] = True
    earlier = {r["c"]: r["entry"][:10].replace("-", "") for r in changing if r.get("earlier")}
    sources, rules, delayed = [], [], False
    rule_acts = [celex, *(r["c"] for r in changing)]
    if len(rule_acts) > 1:
        with ThreadPoolExecutor(min(4, len(rule_acts))) as pool:
            fetched_rules = list(pool.map(with_ctx(lambda act: (act, _eu_rules(act, lang, days=days.values(), changing=act != celex))), rule_acts))
    else:
        fetched_rules = [(act, _eu_rules(act, lang, days=days.values(), changing=act != celex)) for act in rule_acts]
    for act, (passages, problems, in_english) in fetched_rules:
        waits = _starts_later(passages + in_english, first, earlier.get(act, act_start)) if act == celex or act in earlier else False
        if act in earlier and not problems and not waits:
            notes.append(f"{act} amended this act on {_law._iso_date(earlier[act])}, before the first event; its own articles were read and none names a later date")
            continue
        gaps |= problems
        # A date that the patterns miss in Spanish or French can stand in the English text.
        delayed = delayed or waits or any(first < d for rule in in_english for d in _rule_dates(rule))
        sources.append({"id": act, "rules": len(passages)})
        rules += [f"## {act}", "", *(p + "\n" for p in passages)]
    # A corrected date is printed beside the wrong one, so both count here.
    later = [d for rule in rules for d in _rule_dates(rule) if first < d]
    # A repealed act can still govern an old case, and its successor a new one: never "same".
    choose = set(statuses.values()) != {"in_force"} or len(wordings) > 1 or bool(later) or delayed
    # Missing requested article text or unreadable governing rules make the comparison incomplete even when dates differ.
    unreadable = any(gaps.values())
    _save(
        a,
        celex,
        f"{celex}" + (f", Article {a.article}" if a.article else ""),
        days,
        [*body, RULES, "", *rules],
        {
            "events": events,
            "lang": lang,
            "decision": "incomplete" if unreadable else "choose" if choose else "incomplete" if gaps else "same",
            "notes": notes,
            "doubts": doubts,
            "rules_found": sum(s["rules"] for s in sources),
            "changing_acts": sources,
            "act_status": statuses,
            "gaps": list(gaps),
        },
        eu.CELLAR_CELEX + celex,
        eu._eurlex_url(celex, lang),
    )


def add_boe_parser(sub: Any) -> None:
    p = sub.add_parser("applicable", help="Which wording applied to a case: compares dated events and prints the transitional rules")
    p.add_argument("id", help="BOE ID, e.g. BOE-A-1995-25444")
    p.add_argument("--article", help="Article number, title, or short block alias (e.g. 248, dt5, df7; optional for non-consolidated diario acts)")
    p.add_argument("--block", help="Exact BOE block ID, e.g. a248 or df-7")
    p.add_argument("--event", action="append", required=True, help="A dated fact of the case, name=YYYY-MM-DD; repeat for each one")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_boe_applicable)


def add_eu_parser(sub: Any) -> None:
    p = sub.add_parser("applicable", help="Which EU act or version applied to a case, with repeals, transitional rules and corrigenda")
    p.add_argument("celex", help="CELEX of the act as published, e.g. 32019L0771")
    p.add_argument("--article", help="Compare this article only")
    p.add_argument("--event", action="append", required=True, help="A dated fact of the case, name=YYYY-MM-DD; repeat for each one")
    p.add_argument("--lang", default="ENG")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_eu_applicable)
