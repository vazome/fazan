"""Spain's BOE: consolidated acts with every wording they have had, original publications, and the daily summary."""
from __future__ import annotations

import argparse
import contextlib
import copy
from dataclasses import dataclass
from functools import lru_cache
import json
import re
from pathlib import Path
from typing import Any
import unicodedata

from lxml import etree

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, manifest_lock, run_memo, safe_filename, write_artifact
from fazan._law import FRESH_S, TOOL, _TRANSITION, _check_date8
from fazan.act import BOE, EU_IN_BOE, EU_NUMBER
from fazan.passages import ANNULLED, BOE_NOTE, WHOLE, heading, judgments

BOE_API = "https://www.boe.es/datosabiertos/api"
BOE_DIARIO_XML = "https://www.boe.es/diario_boe/xml.php"


def _boe_get(
    path: str,
    accept: str,
    params: dict[str, Any] | None = None,
    ttl_s: int = 0,
    *,
    allow_404: bool = False,
) -> tuple[bytes | None, str, str]:
    """Return (body, final URL, retrieval time)."""
    status, body, answer, final_url = cached_get(
        BOE_API + path,
        params=params,
        headers={"Accept": accept},
        timeout=90.0,
        ttl_s=ttl_s,
        min_interval_s=0.3,
        tool=TOOL,
    )
    if status == 404:
        if allow_404:
            return None, final_url, answer[RETRIEVED_AT]
        die(f"BOE resource not found: {path}", EXIT_NOT_FOUND, tool=TOOL)
    if status != 200:
        die(f"BOE HTTP {status} for {path}: {body[:240].decode('utf-8', 'replace')}", EXIT_UPSTREAM, tool=TOOL)
    return body, final_url, answer[RETRIEVED_AT]


def _boe_json(
    path: str,
    params: dict[str, Any] | None = None,
    ttl_s: int = 0,
    *,
    allow_404: bool = False,
) -> tuple[dict[str, Any] | None, str, str]:
    body, final_url, retrieved_at = _boe_get(path, "application/json", params=params, ttl_s=ttl_s, allow_404=allow_404)
    if body is None:
        return None, final_url, retrieved_at
    try:
        data = json.loads(body.decode("utf-8"))
    except ValueError as exc:
        die(f"BOE invalid JSON for {path}: {exc}", EXIT_UPSTREAM, tool=TOOL)
    if not isinstance(data, dict):
        die(f"BOE answered {path} without a JSON object; this is not the law data", EXIT_UPSTREAM, tool=TOOL)
    st = data.get("status")
    if isinstance(st, dict) and str(st.get("code", "200")) not in ("200", "ok"):
        die(f"BOE API status error: {st}", EXIT_UPSTREAM, tool=TOOL)
    return data, final_url, retrieved_at


def _walk_boe_items(obj: Any):
    if isinstance(obj, dict):
        if "identificador" in obj and "titulo" in obj:
            yield obj
        for v in obj.values():
            yield from _walk_boe_items(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_boe_items(v)


@dataclass(frozen=True)
class Whole:
    """All that BOE has on a consolidated act."""

    meta: dict[str, Any]
    links: Any  # the acts and judgments that BOE lists for it, as in the JSON of /analisis
    index: list[dict[str, Any]]
    root: Any  # every provision with every wording it has had
    url: str
    read_at: str


def whole(boe_id: str, *, ttl_s: int = 0) -> Whole | None:
    """The act in one request; None when BOE does not consolidate it. Its data, its later acts, its index and its text are four addresses too, and
    an answer waits 0.3 s behind the last one: a comparison with seven amending acts asked 25 times, and nearly all its time was that wait."""
    return run_memo(("boe whole", boe_id, bool(ttl_s)), lambda: _whole(boe_id, ttl_s))


def _whole(boe_id: str, ttl_s: int) -> Whole | None:
    path = f"/legislacion-consolidada/id/{boe_id}"
    body, url, read_at = _boe_get(path, "application/xml", ttl_s=ttl_s, allow_404=True)
    if body is None:
        return None
    parts = {etree.QName(part).localname: part for part in _boe_xml(body).xpath("/*/*[local-name()='data']/*")}
    if {"metadatos", "analisis", "texto"} <= parts.keys() and (meta := _as_json(parts["metadatos"]) or {}).get("identificador") == boe_id:
        return _made(meta, _as_json(parts["analisis"]), copy.deepcopy(parts["texto"]), url, read_at)  # alone, or "//version" finds those of the ELI data too
    # Not the layout of January 2027: each part has an address of its own.
    data, _, _ = _boe_json(f"{path}/metadatos", ttl_s=ttl_s, allow_404=True)
    text, url, read_at = _boe_get(f"{path}/texto", "application/xml", ttl_s=ttl_s, allow_404=True)
    if data is None or text is None:
        return None
    links, _, _ = _boe_json(f"{path}/analisis", ttl_s=FRESH_S, allow_404=True)
    first = lambda found: found[0] if isinstance(found, list) and found else found  # noqa: E731
    return _made(first(data.get("data")) or {}, first((links or {}).get("data")), _boe_xml(text), url, read_at)


def _made(meta: dict[str, Any], links: Any, root: Any, url: str, read_at: str) -> Whole:
    return Whole(meta, links, [{"id": b.get("id") or "", "titulo": b.get("titulo") or ""} for b in root.iter("{*}bloque")], root, url, read_at)


def _boe_xml(body: bytes) -> Any:
    try:
        return etree.fromstring(body)
    except etree.XMLSyntaxError as exc:
        die(f"BOE did not return valid XML: {exc}", EXIT_UPSTREAM, tool=TOOL)


def _as_json(part: Any) -> Any:
    """What the JSON of BOE has for an element of its XML: <rango codigo="1320">Ley</rango> is {"codigo": "1320", "texto": "Ley"}."""
    children = [child for child in part if isinstance(child.tag, str)]
    if not children:
        text = (part.text or "").strip()
        return {"codigo": part.get("codigo"), "texto": text} if part.get("codigo") else text or None
    told: dict[str, list[Any]] = {}
    for child in children:
        told.setdefault(etree.QName(child).localname, []).append(_as_json(child))
    return {name: found[0] if len(found) == 1 else found for name, found in told.items()}


def _boe_field_text(val: Any) -> Any:
    return val.get("texto") if isinstance(val, dict) else val


def _as_list(val: Any) -> list[Any]:
    """BOE's JSON gives a single child as an object, several as a list and none as null."""
    return val if isinstance(val, list) else [] if val is None else [val]


def cmd_boe_search(a: argparse.Namespace) -> None:
    frm = _check_date8(a.frm, "--from")
    to = _check_date8(a.to, "--to")
    qs = a.query if a.raw else " and ".join(f"{a.field}:{w}" for w in a.query.split())
    q: dict[str, Any] = {
        "query": {"query_string": {"query": qs}},
        "sort": [{"fecha_publicacion": "desc"}],
    }
    # BOE ignores a range of publication dates in the query, so it is applied here.
    most = 1000 if frm or to else a.limit
    j, _, _ = _boe_json("/legislacion-consolidada", params={"query": json.dumps(q), "limit": most, "offset": 0})
    raw_data = j.get("data") or []
    items = list(_walk_boe_items(raw_data)) if isinstance(raw_data, dict) else raw_data
    before_date = 0
    if frm or to:
        if len(items) >= most:
            info(f"WARNING: BOE has {most} or more laws with these words, and only the first {most} were looked at: use more words", tool=TOOL)
        before_date = len(items)
        items = [x for x in items if (frm or "") <= (x.get("fecha_publicacion") or "") <= (to or "9")]
    if not items:
        date_parts = [p for p in (f"--from {frm}" if frm else "", f"--to {to}" if to else "") if p]
        date_s = f" ({' '.join(date_parts)})" if date_parts else ""
        if before_date:
            die(
                f"No BOE consolidated laws matched {qs!r}{date_s}; {before_date} matched before date filtering (widen or omit --from/--to). This does not show that no such law exists",
                EXIT_NOT_FOUND,
                tool=TOOL,
            )
        where = "only the titles of acts, not their text (`--field texto` does that)" if a.field == "titulo" else "the text of acts"
        hint = "" if a.raw else f"; BOE searched {where}" + (" with AND, so fewer words may help" if len(a.query.split()) > 1 else "")
        die(f"No BOE consolidated laws matched {qs!r}{date_s}{hint}. This does not show that no such law exists", EXIT_NOT_FOUND, tool=TOOL)
    for x in items[: a.limit]:
        emit({
            "id": x.get("identificador"),
            "titulo": x.get("titulo"),
            "rango": _boe_field_text(x.get("rango")),
            "ambito": _boe_field_text(x.get("ambito")),  # Estatal or Autonómico: regions number their laws too
            "departamento": _boe_field_text(x.get("departamento")),
            "publicada": x.get("fecha_publicacion"),
            "actualizada": x.get("fecha_actualizacion"),
            "vigencia_agotada": x.get("vigencia_agotada"),
            "estado": _boe_field_text(x.get("estado_consolidacion")),
            "url_eli": x.get("url_eli"),
            "url_html": x.get("url_html_consolidada"),
        })


_ES_MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()


_REPEALED = re.compile(r"\bnorma derogada\b", re.I)
_LATER_TOLD = re.compile(r"\b(?:t[eé]ngase en cuenta|no obstante)\b", re.I)  # what comes behind it can have a day of its own


def _boe_note_repeal_date(note: str) -> str:
    """Date (YYYYMMDD) from which BOE's opening note says the act was repealed, "" if it gives none."""
    told = _REPEALED.search(note)
    words = _LATER_TOLD.split(note[told.end():])[0] if told else ""
    m = re.search(r"(?:\befectos (?:de|desde)(?:l| el)?|\bdesde el) (\d{1,2})\.?[ºo]? de ([a-z]+) de (\d{4})", words, re.I)
    if not m or m[2].lower() not in _ES_MONTHS:
        return ""
    return f"{m[3]}{_ES_MONTHS.index(m[2].lower()) + 1:02d}{int(m[1]):02d}"


def _boe_note_last_hour(note: str) -> str:
    """Date (YYYYMMDD) from whose first minute BOE's opening note says the act is over, as of a state of alarm, "" if it gives none."""
    m = re.search(r"\bfinaliz[óo] a las 0?0:00 horas del(?: d[ií]a)? (\d{1,2})\.?[ºo]? de ([a-z]+) de (\d{4})", note, re.I)
    return f"{m[3]}{_ES_MONTHS.index(m[2].lower()) + 1:02d}{int(m[1]):02d}" if m and m[2].lower() in _ES_MONTHS else ""


def opening_note(root: Any) -> tuple[str, str]:
    """BOE's note on the act as a whole, its newest text first, and the day (YYYYMMDD) from which it says that the act was repealed, or "".

    Where a single provision lasted longer, BOE's data say that the act was not repealed: only this note tells it. It seldom writes a day then, but
    each of its texts has one.
    """
    texts = []
    for block in root.xpath("//*[local-name()='bloque'][@tipo='nota_inicial']")[:1]:
        texts = [(v.get("fecha_publicacion") or "", " ".join("".join(v.itertext()).split()), v.get("fecha_vigencia") or v.get("fecha_publicacion") or "") for v in block.xpath("./*[local-name()='version']") or [block]]
    texts.sort(key=lambda text: text[0], reverse=True)
    days = [_boe_note_repeal_date(words) or day for _, words, day in texts if _REPEALED.search(words)]
    return " ".join(words for _, words, _ in texts), min((day for day in days if day), default="")


_KIND = r"(?:disposici[oó]n(?:es)?|adicional(?:es)?|transitorias?|final(?:es)?)"
_COUNT = r"(?:\d+|primera|segunda|tercera|cuarta|quinta|sexta|s[eé]ptima|octava|novena|(?:un|duo)?d[eé]cima|decimo\w+|(?:vi|tri)g[eé]sima|[uú]nica)"
_NO_ARTICLE = re.compile(rf"norma derogada,?(?: con efectos [^,]+,)? (?:excepto|salvo) (?:(?:sus?|las?|y|e|a|{_KIND}|{_COUNT})(?:[\s,]+|(?=,)))+(?:con efectos [^,]+, )?por la disposici[oó]n derogatoria ", re.I)


def _ended_with_the_act(note: str, provision: str) -> bool:
    """Whether BOE's note leaves no doubt that this article did not outlive the act: it spares only provisions of other kinds."""
    return bool(re.fullmatch(r"a\d.*", provision)) and not _LATER_TOLD.search(note) and not re.search(r"\bvig(?:or|encia|ente)", note, re.I) and len(_NO_ARTICLE.findall(note)) == len(_REPEALED.findall(note))


def _boe_act_status(meta: dict[str, Any], cutoff: str, note: str = "", repealed: str = "", provision: str = "") -> tuple[str, str]:
    """Whether the act as a whole was in force on cutoff: (in_force | not_in_force | not_yet_in_force | unknown, text).

    note, repealed: what `opening_note` gives. provision: the ID of the block in question, as one article can have ended where another did not.

    BOE repeals an act without closing its blocks, so their dates alone make a repealed act look current.
    An act can end in stages: fecha_derogacion is then the last stage, and only the opening note tells the first.
    """
    ended = min((d for d in (meta.get("fecha_derogacion"), meta.get("fecha_anulacion")) if d), default="") or _boe_note_last_hour(note)
    starts = meta.get("fecha_vigencia") or ""
    if ended and ended <= cutoff:
        return "not_in_force", f"ACT NOT IN FORCE since {ended}"
    if starts > cutoff:
        return "not_yet_in_force", f"ACT NOT YET IN FORCE, starts {starts}"
    first_end = _boe_note_repeal_date(note) or ("" if ended else repealed)
    if first_end and first_end <= cutoff:
        if not ended and _ended_with_the_act(note, provision):
            return "not_in_force", f"ACT NOT IN FORCE since {first_end}, and this article is not among those that lasted longer; BOE note: {note[:400]}"
        return "unknown", f"CHECK: act repealed from {first_end}, only some provisions lasted longer; BOE note: {note[:400]}"
    if not ended and not first_end and _REPEALED.search(note):
        return "unknown", f"CHECK: act repealed on a day that BOE does not give; BOE note: {note[:400]}"
    if meta.get("vigencia_agotada") == "S" and not ended:
        if cutoff >= _law._today8():
            return "not_in_force", "ACT NOT IN FORCE (BOE gives no end date)"
        return "unknown", "CHECK: the act has expired and BOE gives no end date; confirm it applied on the date asked"
    if not starts and (meta.get("fecha_publicacion") or "") > cutoff:
        return "not_yet_in_force", f"ACT NOT YET PUBLISHED, published {meta.get('fecha_publicacion')}"
    if not starts:
        return "unknown", "CHECK: BOE gives no date of entry into force for the act"
    told = "; BOE gives no start date, this one is read from the act's own words" if meta.get("start_in_text") else ""
    return "in_force", f"act in force on {cutoff}" + (f", ends {ended}" if ended else "") + told


def _boe_versions(root: Any) -> list[tuple[str, str]]:
    """(fecha_publicacion, fecha_vigencia) of every version in the act."""
    return [(v.get("fecha_publicacion") or "", v.get("fecha_vigencia") or "") for v in root.xpath("//*[local-name()='version']")]


def _boe_removed_from(block: Any, vers: list[Any], act_versions: list[tuple[str, str]]) -> tuple[str, str] | None:
    """(first possible, certain) day (YYYYMMDD) a block is no longer part of the act; None if never removed.

    BOE's fecha_caducidad is often only the publication date of the removing act. The other wordings published
    that day tell when it took effect; where they disagree or are missing, the days in between are uncertain.
    BOE also uses unusable dates such as 00000001: ("", "").
    """
    caducidad = block.get("fecha_caducidad") or ""
    if not caducidad:
        return None
    if not re.fullmatch(r"(1[89]|20)\d{6}", caducidad):
        return "", ""
    last = max((v.get("fecha_vigencia") or "" for v in vers), default="")
    if last > caducidad:
        return last, last
    starts = [start for published, start in act_versions if published == caducidad and start >= caducidad]
    if starts:
        return min(starts), max(starts)
    if any(start == caducidad for _, start in act_versions):
        return caducidad, caducidad
    return caducidad, f"{int(caducidad[:4]) + 1}{caducidad[4:]}"


@lru_cache(maxsize=4)
def _grid(rows: Any) -> dict[Any, list[str]]:
    """The cells of each row of a table, with an empty one wherever a cell from the left or from above reaches."""
    grid: dict[Any, list[str]] = {}
    taken: dict[int, int] = {}  # column -> how many more rows a cell from above covers
    for tr in rows.iterchildren("{*}tr"):
        cells: list[str] = []
        below: dict[int, int] = {}
        for cell in tr.xpath("./*[local-name()='td' or local-name()='th']"):
            while taken.get(len(cells)):
                cells.append("")
            wide, high = (int(n) if (n := cell.get(k) or "1").isdigit() else 1 for k in ("colspan", "rowspan"))
            wide = min(max(wide, 1), 1000)
            below |= dict.fromkeys(range(len(cells), len(cells) + wide), (high or 100_000) - 1)  # 0: down to the last row
            cells += [" ".join("".join(cell.itertext()).split()), *[""] * (wide - 1)]
        while taken.get(len(cells)):
            cells.append("")
        taken = {column: n - 1 for column, n in taken.items() if n > 1} | {column: n for column, n in below.items() if n}
        grid[tr] = cells
    return grid


def _row(tr: Any) -> str:
    """A row of a table on one line. Empty cells stay: in a table of public holidays they tell which region a mark belongs to."""
    cells = _grid(tr.getparent())[tr]
    return f"| {' | '.join(cells)} |" if len(cells) > 1 and any(cells) else "".join(cells)


# In the editors' notes each day behind one of these verbs is a day of effect: "con efectos de", "surte efectos para los períodos impositivos que se
# inicien a partir del", "el apartado 1 entra en vigor el ..., y el 3, el ...", "se aplicará desde el". A list of the whole phrases missed a third of them.
_HAS_EFFECT = re.compile(r"\b(?:(?:con|surt\w*|produ\w*|tien\w*|tend\w*|tuv\w*) efectos?|en vigor|aplicables?|de aplicación|se aplica(?:n|rá|rán)?)\b", re.I)
_FROM_DAY = re.compile(rf"(?:(?<=\befectos)|(?<=\befecto)) de(?: d[ií]a)? (?P<at>{_law.DAY})|\b(?P<how>desde|a partir del?|el|hasta)(?: el)?(?: d[ií]a)? (?P<day>{_law.DAY})", re.I)
# "no será de aplicación hasta el", "hasta el ... continuará siendo de aplicación la redacción anterior". "Con efectos hasta el" ends one, and starts none.
_NOT_BEFORE = re.compile(r"\bno (?:se|ser|es|son|entr|result|surt|produc|tend|tien)\w*\b|\bcontinuar(?:á|án)\b", re.I)
# The paragraph after the one that names the act: "Esta modificación tiene efectos ..., según establece la disposición final 7 de la citada Ley".
_BY_THE_EDITORS = re.compile(r"(?:Téngase|Atención|Est[aeo]s?|L[aeo]s?|El|Aplicables?|Se aplica(?:n|rá|rán)?|No obstante)\b")


def _days_of_effect(words: str) -> set[str]:
    """Every day from which a note says that a change, or a part of it, has effect."""
    days = set()
    for found in _FROM_DAY.finditer(words):
        before = words[max(0, found.start() - 260) : found.start() + 1]
        if re.search(rf"\bentre el (?:{_law.DAY}|\d+ de \w+) y .$", before, re.I):
            continue  # the last day of a time, and not its first
        if (found["how"] or "").lower() != "hasta":
            tells = _HAS_EFFECT.search(before)
        else:
            tells = _NOT_BEFORE.search(words[max(0, found.start() - 160) : found.end() + 60]) and _HAS_EFFECT.search(words)
        if tells:
            days.add(_law.dates_in(found["at"] or found["day"])[0])
    return days


def _effects(version: Any) -> list[str]:
    """The days from which BOE's notes say that parts of this wording have effect, where no wording of the same act starts on that day.

    A note of class noDesde20120901 stands above the wording until that day: "esta última actualización del apartado 1 surte efectos desde el
    1 de septiembre de 2012". A note below it says so of each change, with the act that made it: only those of this wording's own act count.
    An act that changes an article from two days on has a wording for each of them, and the later one repeats the notes of the first."""
    act, days = version.get("id_norma") or "-", set()
    for note in version.iter("{*}blockquote"):
        if until := re.fullmatch(r"noDesde((?:19|20)\d{6})", note.get("class") or ""):
            days.add(until[1])
        own = False  # whether the act named last is the one that made this wording
        for line in note.iter("{*}p"):
            words, old, _ = " ".join("".join(line.itertext()).split()).partition("Redacción anterior")
            by_it = bool(re.search(rf"\b{re.escape(act)}(?!\d)", words))
            same = by_it or own and not re.search(r"\bBOE-[A-Z]-\d{4}-\d+", words)
            if by_it or same and _BY_THE_EDITORS.match(words):
                days |= _days_of_effect(words)
            own = same and not old
    of_act = version.itersiblings("{*}version", preceding=True), version.itersiblings("{*}version")
    return sorted(days - {version.get("fecha_vigencia")} - {v.get("fecha_vigencia") for side in of_act for v in side if v.get("id_norma") == act})


def order(version: Any) -> tuple[str, str]:
    """BOE writes each wording on top of the ones published before it, so the last PUBLISHED one that has started is the text in force, also when
    an earlier-published one starts later."""
    return version.get("fecha_publicacion") or "", version.get("fecha_vigencia") or ""


def _extract_boe_xml(
    xml_bytes: bytes,
    *,
    as_of: str | None = None,
    all_versions: bool = False,
    show_removed: bool = False,
    act_note: str = "",
    act_starts: str = "",
    act_versions: list[tuple[str, str]] | None = None,
) -> tuple[str, dict[str, int]]:
    """Extract the wording in force on as_of (default: today) from BOE consolidated XML.

    Removed blocks are listed at the end instead of printed; show_removed prints their last wording, marked.
    act_note goes into every heading, so that a passage copied from an act no longer in force still says so.
    act_starts is set for an act not yet in force: provisions BOE starts earlier are marked with their own date.
    act_versions are the version dates of the whole act, needed when xml_bytes is a single block.
    """
    counts = {"included": 0, "future": 0, "skipped": 0, "removed": 0, "undated": 0}
    try:
        root = etree.fromstring(xml_bytes)
        blocks = root.xpath("//*[local-name()='bloque']")
    except etree.XMLSyntaxError as exc:
        die(f"BOE did not return valid XML: {exc}", EXIT_UPSTREAM, tool=TOOL)
    if not blocks:
        die("BOE answered without any provision (<bloque>); this is not the law text", EXIT_UPSTREAM, tool=TOOL)

    if act_versions is None:
        act_versions = _boe_versions(root)
    cutoff = as_of or _law._today8()
    lines: list[str] = []
    omitted: list[str] = []
    for b in blocks:
        label = " — ".join(p for p in (b.get("id", ""), b.get("titulo", "")) if p)
        if b.get("tipo") == "nota_inicial":
            label = f"{WHOLE} — BOE's note on the whole act"
        vers = b.xpath("./*[local-name()='version']")
        notes: list[str] = [act_note] if act_note else []
        if act_starts and any("" < (v.get("fecha_vigencia") or "") <= cutoff for v in vers):
            notes = [f"act as a whole starts {act_starts}, BOE starts this provision earlier"]

        marked: dict[int, str] = {}  # which of several wordings printed for one day is in doubt, and why
        removed = _boe_removed_from(b, vers, act_versions)
        if removed == ("", "") and cutoff < _law._today8():
            counts["undated"] += 1
            notes.append("CHECK: later removed on a date BOE does not give; confirm it applied on the date asked")
        elif removed and removed[0] <= cutoff < removed[1]:
            counts["undated"] += 1
            notes.append(f"CHECK: removed by an act that took effect between {removed[0]} and {removed[1]}; confirm it applied on the date asked")
        elif removed and removed[1] <= cutoff:
            counts["removed"] += 1
            since = f"since {removed[1]}" if removed[1] else "(date not given by BOE)"
            if removed[0] != removed[1]:
                since = f"between {removed[0]} and {removed[1]}"
            if not (show_removed or all_versions):
                omitted.append(f"- {label}: removed {since}")
                continue
            notes.append(f"REMOVED {since}, NOT IN FORCE; last wording")

        if not vers:
            chosen = [b]
        elif all_versions:  # the BOE puts some of them in an order of its own
            chosen = sorted(vers, key=order)
        else:
            dated = sorted((v for v in vers if v.get("fecha_vigencia")), key=order)
            undated = sorted((v for v in vers if not v.get("fecha_vigencia")), key=lambda v: v.get("fecha_publicacion") or "")
            started = [v for v in dated if v.get("fecha_vigencia") <= cutoff]
            published = [v for v in undated if (v.get("fecha_publicacion") or "") <= cutoff]
            upcoming = sorted((v for v in dated if v.get("fecha_vigencia") > cutoff), key=lambda v: v.get("fecha_vigencia"))
            # One day is given for a whole wording, and a part of it can have effect later, or had it before: VAT of 21 % stands in a
            # wording of 15 July 2012, and was owed from 1 September. All are printed, or the wrong one would pass for the law.
            late = [(n, d[-1]) for n, v in enumerate(started) if (d := [d for d in _effects(v) if d > cutoff])]
            early = [(v, d[0]) for v in upcoming if (d := [d for d in _effects(v) if d <= cutoff])]
            already = [f"CHECK: BOE starts this wording on {v.get('fecha_vigencia')}, and a part of it had effect already from {d}, see BOE's note on it" for v, d in early]
            if started or published:
                chosen = [(started or published)[-1]]
                merged = [v for v in upcoming if started and order(v) < order(chosen[0])]
                later = [v for v in upcoming if v not in merged]
                if merged:
                    counts["undated"] += 1
                    notes.append(
                        f"CHECK: this text may already contain a change by {merged[-1].get('id_norma')} "
                        f"that starts only on {merged[-1].get('fecha_vigencia')}"
                    )
                if later:
                    notes.append(f"new wording from {later[0].get('fecha_vigencia')}")
                if started and late:
                    first, until = late[0][0], max(d for _, d in late)
                    chosen = started[max(first - 1, 0):]
                    marked = {n: f"CHECK: a part of this wording has effect only from {until}, see BOE's note on it" for n in range(len(chosen))}
                    if first:
                        marked[0] = f"CHECK: the next wording had replaced it, but a part of that has effect only from {until}"
                if newer := [v for v in published if (v.get("fecha_publicacion") or "") > (chosen[-1].get("fecha_publicacion") or "")]:
                    notes.append(f"CHECK: newer wording published {newer[-1].get('fecha_publicacion')} has no effective date in BOE data")
                    # Two decrees of one day that start on two days make one wording without a date. The older one alone would pass for the law of this day.
                    chosen = [*chosen, newer[-1]]
                if early:
                    marked.setdefault(len(chosen) - 1, f"CHECK: a part of the next wording had effect already from {early[0][1]}")
                    marked |= dict(enumerate(already, len(chosen)))
                    chosen = [*chosen, *(v for v, _ in early)]
            elif early:  # a provision added in July "con efectos desde el 1 de enero" was not in force in April, said the answer
                chosen = [v for v, _ in early]
                marked = dict(enumerate(already))
            else:
                counts["future"] += 1
                first = upcoming[0].get("fecha_vigencia") if upcoming else "an unknown date"
                if as_of or not upcoming:
                    counts["skipped"] += 1
                    omitted.append(f"- {label}: not in force on the date asked; first wording from {first}")
                    continue
                chosen = [upcoming[0]]
                notes.append(f"NOT YET IN FORCE, starts {first}")
            if marked or any(not v.get("fecha_vigencia") for v in chosen):
                counts["undated"] += 1

        counts["included"] += 1
        for n, v in enumerate(chosen):
            fv = v.get("fecha_vigencia") or ""
            norma = v.get("id_norma") or ""
            meta_bits = [*(notes if n == 0 or all_versions else []), *([marked[n]] if n in marked else [])]
            # BOE leaves annulled words in the article and says so only in a note.
            if any(judgments(" ".join("".join(n.itertext()).split())) for n in v.iter("{*}blockquote") if n.get("class") != "sangrado"):
                meta_bits.append(f"{ANNULLED} or limited by a court, see the BOE note below")
            if all_versions and fv > cutoff:
                meta_bits.append(f"NOT YET IN FORCE, starts {fv}")
            if all_versions:
                meta_bits += [f"a part has effect only from {d}" if d > fv else f"a part had effect already from {d}" for d in _effects(v)]
            if fv:
                meta_bits.append(f"vigente desde {fv}")
            elif vers:
                meta_bits.append(f"no effective date in BOE data, published {v.get('fecha_publicacion') or 'unknown'}")
            if norma:
                meta_bits.append(f"norma {norma}")
            if label or meta_bits:
                lines.append(heading(label, meta_bits))
            for el in v.iter():
                if not isinstance(el.tag, str):
                    continue
                lname = etree.QName(el).localname
                if lname in ("p", "h4", "h5", "h6", "blockquote", "tr") and next(el.iterancestors("{*}tr"), None) is None:
                    # In consolidated texts a blockquote is a note by BOE's editors. It often quotes the PREVIOUS
                    # wording, which must not pass for the law of this version. "sangrado" is the exception: the new
                    # wording that an amending act enacts.
                    block = el if lname == "blockquote" else next(el.iterancestors("{*}blockquote"), None)
                    note = b.get("tipo") == "nota_inicial" or block is not None and block.get("class") != "sangrado"
                    if lname == "blockquote" and el.xpath(".//*[local-name()='p']"):
                        continue
                    t = _row(el) if lname == "tr" else " ".join("".join(el.itertext()).split())
                    if t:
                        lines.append(BOE_NOTE + t if note else t)
        lines.append("")
    if omitted:
        lines += ["## Not printed: provisions not in force on the date asked", "", *omitted]
    return "\n".join(lines).strip() + "\n", counts


_ES_UNITS = (
    "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis diecisiete "
    "dieciocho diecinueve veinte veintiuno veintidos veintitres veinticuatro veinticinco veintiseis veintisiete "
    "veintiocho veintinueve"
).split()
_ES_TENS = "treinta cuarenta cincuenta sesenta setenta ochenta noventa".split()
_ES_HUNDREDS = "ciento doscientos trescientos cuatrocientos quinientos seiscientos setecientos ochocientos novecientos".split()
_ES_ORDINALS = "primero segundo tercero cuarto quinto sexto septimo octavo noveno decimo".split()


def _es_number_words(n: int) -> set[str]:
    """Unaccented Spanish names of article number 1-999 (some acts spell them out: 'Articulo ciento siete')."""
    def below_100(k: int) -> str:
        if k < 30:
            return _ES_UNITS[k]
        tens, unit = divmod(k, 10)
        return _ES_TENS[tens - 3] + (f" y {_ES_UNITS[unit]}" if unit else "")

    hundreds, rest = divmod(n, 100)
    if n == 100:
        words = {"cien"}
    elif hundreds:
        words = {_ES_HUNDREDS[hundreds - 1] + (f" {below_100(rest)}" if rest else "")}
    else:
        words = {below_100(rest)}
    if n <= 10:
        words.add(_ES_ORDINALS[n - 1])
    return words


_ORDINAL_GAP = re.compile(rf"(\d)\s*-?\s*({_law.ORDINAL})\b")


def _normalize_boe_title(text: str) -> str:
    """Normalize BOE block titles (including NBSPs, accents, case, trailing punctuation, ordinal spacing)."""
    decomposed = unicodedata.normalize("NFKD", text.replace("\u00a0", " "))
    ascii_ish = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = " ".join(ascii_ish.lower().split()).rstrip(".:;- ")
    return _ORDINAL_GAP.sub(r"\1 \2", cleaned)


def _boe_index_blocks(boe_id: str, *, ttl_s: int = 0) -> list[dict[str, Any]]:
    j, _, _ = _boe_json(f"/legislacion-consolidada/id/{boe_id}/texto/indice", ttl_s=ttl_s)
    assert j is not None
    blocks: list[dict[str, Any]] = []

    def walk(o: Any) -> None:
        if isinstance(o, dict):
            if "id" in o and ("titulo" in o or "fecha_actualizacion" in o):
                blocks.append(o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(j.get("data", j))
    return blocks


_DISP_PREFIX = {"dt": "disposicion transitoria", "df": "disposicion final", "da": "disposicion adicional", "dd": "disposicion derogatoria"}
_DISP_ORDINAL = {
    1: ("primera", "unica"), 2: ("segunda",), 3: ("tercera",), 4: ("cuarta",), 5: ("quinta",),
    6: ("sexta",), 7: ("septima",), 8: ("octava",), 9: ("novena",), 10: ("decima",),
    11: ("undecima",), 12: ("duodecima",), 13: ("decimotercera",), 14: ("decimocuarta",), 15: ("decimoquinta",),
}


def _resolve_boe_articles(blocks: list[dict[str, Any]], spec: str, boe_id: str, *, every: bool = False) -> list[dict[str, Any]]:
    """Resolve one or more comma-separated article/title specs against BOE index blocks. A decree and the regulation that it approves each have
    an article 4: every=True gives all of them."""
    raw_items = [part.strip() for part in spec.split(",") if part.strip()]
    if not raw_items:
        die("--article requires at least one article number or title", EXIT_USAGE, tool=TOOL)

    indexed = [(b, _normalize_boe_title(str(b.get("titulo") or ""))) for b in blocks]
    resolved: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for raw in raw_items:
        norm = _normalize_boe_title(raw)
        if short := re.fullmatch(r"(?:d\. ?([tfad])\.?|d([tfad])\.?)[ -]?(\d{1,2})[ao]?", norm):  # dt.13, D.T. 13, DT 13ª
            norm = f"d{short[1] or short[2]}{short[3]}"
        norm = re.sub(r"^anexo(?=(?:[ivx]+|\d+)$)", "anexo ", norm)
        candidates = {norm}
        if not norm.startswith(("articulo ", "disposicion ", "preambulo", "exposicion", "anexo", "titulo ", "capitulo ", "seccion ", "libro ")):
            candidates |= {f"articulo {norm}", f"art {norm}"}
        if norm in ("unico", "articulo unico"):
            candidates.add("articulo unico")
        if kind := re.fullmatch(r"(?:disposicion )?(transitoria|final|adicional|derogatoria) (\d{1,2})", norm):
            norm = f"d{kind[1][0] if kind[1] != 'derogatoria' else 'd'}{kind[2]}"
        if named := re.fullmatch(r"(dt|df|da|dd|transitoria|final|adicional|derogatoria)[-\s]?([a-z]+(?: [a-z]+)?)", norm):  # DF cuarta, dfcuarta, transitoria decimotercera
            candidates.add(f"{_DISP_PREFIX.get(named[1]) or f'disposicion {named[1]}'} {named[2]}")
        dm = re.fullmatch(r"(dt|df|da|dd)[-\s]?(\d{1,2}|unica)?", norm)
        if dm:
            prefix = _DISP_PREFIX[dm[1]]
            if not dm[2] or dm[2] == "unica":
                candidates |= {f"{prefix} unica", f"{prefix} primera"}
            else:
                n = int(dm[2])
                candidates.add(f"{prefix} {n}")
                for word in _DISP_ORDINAL.get(n, ()):
                    candidates.add(f"{prefix} {word}")

        matches = [b for b, _ in indexed if str(b.get("id") or "").lower() == raw.lower()] or [b for b, ntit in indexed if ntit in candidates]
        if dm and dm[2] == "1":  # an annex can have an "única" of its own
            matches = [b for b, ntit in indexed if b in matches and not ntit.endswith(" unica")] or matches
        if not matches:
            # Match exact BOE block IDs like dt-5, dfseptima, a248
            compact = norm.replace("-", "").replace(" ", "")
            matches = [b for b, _ in indexed if str(b.get("id") or "").lower().replace("-", "") == compact]
        num = re.fullmatch(r"(?:articulo )?([1-9]\d{0,2})( .+)?", norm)
        if not matches and num:
            spelled = {f"articulo {w}{num[2] or ''}" for w in _es_number_words(int(num[1]))}
            matches = [b for b, ntit in indexed if ntit in spelled]
        if not matches:
            hints = [
                f"{b.get('id')} ({b.get('titulo')})"
                for b, ntit in indexed
                if norm in ntit
            ][:5]
            if not hints and (kind := _DISP_PREFIX.get(dm[1]) if dm else next((name for name in _DISP_PREFIX.values() if norm.startswith(name[:-1])), None)):
                hints = [f"{b.get('id')} ({b.get('titulo')})" for b, ntit in indexed if ntit.startswith(kind[:-1])]  # every one of its kind
                hints = hints or [f"no {kind}, but {', '.join(str(b.get('titulo')) for b, ntit in indexed if ntit.startswith('disposicion')) or 'no disposiciones at all'}"]
            hint_s = f" Closest matches: {', '.join(hints)}" if hints else ""
            die(f"{boe_id} has no article {raw!r}.{hint_s or f' `fazan law boe index {boe_id}` lists its articles.'}", EXIT_NOT_FOUND, tool=TOOL)
        if len(matches) > 1 and not every:
            names = [str(b.get("id")) for b in matches[:5]]
            die(f"{boe_id} has {len(matches)} provisions called {raw!r}, such as one of the decree and one of the regulation that it approves. Ask for them by these names: {' '.join(names)}", EXIT_USAGE, tool=TOOL)
        for chosen in matches:
            bid = str(chosen.get("id") or "")
            if not bid or bid in seen_ids:
                continue
            seen_ids.add(bid)
            resolved.append(chosen)
    return resolved


# "La presente Instrucción será aplicada desde el día 2 de agosto de 2026": a whole paragraph that opens with the act itself.
_OWN_START = re.compile(
    r"(?:(?:La|El|Esta|Este) (?:presente )?(?:instrucci[oó]n|circular|orden|resoluci[oó]n|acuerdo|real decreto|decreto|ley|reglamento|convenio|protocolo))"
    r" (?:entrar[aá] en vigor|ser[aá] (?:aplicad[oa]|aplicable|de aplicaci[oó]n)|se aplicar[aá]|(?:surtir|producir|tendr)[aá] efectos?)"
    rf" (?:(?:desde|a partir de|con efectos de)l? )?(?:el )?(?:d[ií]a )?(?P<day>{_law.DAY})(?P<rest>.*)",
    re.I,
)
_EXCEPTIONS = re.compile(r"\b(?:salvo|excepto|excepci[oó]n|no obstante|hasta)\b", re.I)
_STARTS = re.compile(r"\b(?:en vigor|aplicar[aá]n?|aplicables?|de aplicaci[oó]n|efectos?)\b", re.I)


def _own_start(paragraphs: list[str]) -> tuple[str, str]:
    """(YYYYMMDD, the sentence) with which an act dates its own start. ("", "") when it gives none or several, or when
    an exception or another date for a start stands anywhere in it."""
    found = [(m, p) for p in paragraphs if (m := _OWN_START.fullmatch(p))]
    days = {d for m, _ in found for d in _law.dates_in(m["day"])}
    if len(days) != 1 or any(_EXCEPTIONS.search(m["rest"]) or _law.dates_in(m["rest"]) for m, _ in found):
        return "", ""
    told = {p for _, p in found}
    if any(p not in told and re.match(r"(?:no obstante|sin embargo|asimismo|los?|las?|el)\b", p, re.I) and _STARTS.search(p) and _law.LIMIT.search(p) for p in paragraphs):
        return "", ""
    return days.pop(), found[0][1]


def is_judicial(meta: dict[str, str]) -> bool | None:
    """Whether a BOE document comes from a court; None when BOE gives no type. The Constitutional Court's rulings on treaties are "Declaración", as are some government acts."""
    if not meta["rango"]:
        return None
    return meta["rango"] in ("Sentencia", "Auto", "Providencia") or (meta["rango"] == "Declaración" and meta["departamento"].startswith("Tribunal"))


def _extract_boe_diario_xml(xml_bytes: bytes, boe_id: str) -> tuple[dict[str, str], str]:
    """Parse BOE diario XML (<documento>), rejecting <error> pages and reading <texto> only."""
    try:
        root = etree.fromstring(xml_bytes)
    except etree.XMLSyntaxError as exc:
        die(f"BOE diario XML parse error for {boe_id}: {exc}", EXIT_UPSTREAM, tool=TOOL)

    root_name = etree.QName(root).localname if isinstance(root.tag, str) else ""
    if root_name not in ("documento", "error"):
        die(f"BOE did not return the document {boe_id} but a <{root_name}> page", EXIT_UPSTREAM, tool=TOOL)
    if root_name == "error":
        desc = " ".join("".join(root.itertext()).split())[:200]
        die(f"BOE document not found: {boe_id}" + (f" ({desc})" if desc else ""), EXIT_NOT_FOUND, tool=TOOL)

    def _meta_text(tag: str) -> str:
        vals = root.xpath(f"./*[local-name()='metadatos']/*[local-name()='{tag}']/text()")
        return " ".join(str(vals[0]).split()) if vals else ""

    found_id = _meta_text("identificador")
    if found_id and found_id != boe_id:
        die(f"BOE answered with {found_id} instead of {boe_id}", EXIT_UPSTREAM, tool=TOOL)
    meta = {
        "titulo": _meta_text("titulo") or boe_id,
        "rango": _meta_text("rango"),
        "departamento": _meta_text("departamento"),
        "url_eli": _meta_text("url_eli"),
        "fecha_publicacion": _meta_text("fecha_publicacion"),
        "fecha_vigencia": _meta_text("fecha_vigencia"),
        "vigencia_agotada": _meta_text("vigencia_agotada"),
        "fecha_derogacion": _meta_text("fecha_derogacion"),
        "fecha_anulacion": _meta_text("fecha_anulacion"),
    }

    textos = root.xpath("./*[local-name()='texto']")
    if not textos:
        die(f"BOE diario XML for {boe_id} has no <texto> element", EXIT_NOT_FOUND, tool=TOOL)

    lines: list[str] = []
    for el in textos[0].iter():
        if not isinstance(el.tag, str):
            continue
        lname = etree.QName(el).localname
        if lname in ("p", "h4", "h5", "h6", "blockquote", "tr") and next(el.iterancestors("{*}tr"), None) is None:
            t = _row(el) if lname == "tr" else " ".join("".join(el.itertext()).split())
            if t:
                lines.append(t)
    if not lines:
        lines = [" ".join(t.split()) for t in textos[0].itertext() if t.strip()]
    if not lines:
        die(f"BOE has no text of {boe_id}, only its pages as images: {_meta_text('url_pdf')} (save it with `fazan sources get` and read it)", EXIT_NOT_FOUND, tool=TOOL)
    meta["start_in_text"] = ""
    if not meta["fecha_vigencia"]:
        meta["fecha_vigencia"], meta["start_in_text"] = _own_start(lines)
    return meta, "\n\n".join(lines).strip() + "\n"


def _extract_boe_diario_analisis(xml_bytes: bytes, boe_id: str) -> dict[str, Any]:
    """Parse <analisis> from BOE diario XML into the same shape used for consolidated analysis."""
    try:
        root = etree.fromstring(xml_bytes)
    except etree.XMLSyntaxError as exc:
        die(f"BOE diario XML parse error for {boe_id}: {exc}", EXIT_UPSTREAM, tool=TOOL)
    an = root.xpath("./*[local-name()='analisis']")
    if not an:  # None: BOE gave no analysis, which is not the same as an empty list
        return {"materias": [], "notas": [], "referencias": {"anteriores": None, "posteriores": None}}
    node = an[0]
    materias = [" ".join("".join(m.itertext()).split()) for m in node.xpath("./*[local-name()='materias']/*[local-name()='materia']")]
    notas = [" ".join("".join(n.itertext()).split()) for n in node.xpath("./*[local-name()='notas']/*[local-name()='nota']")]

    def _refs(group: str, item: str) -> list[dict[str, str]]:
        out = []
        for el in node.xpath(f"./*[local-name()='referencias']/*[local-name()='{group}']/*[local-name()='{item}']"):
            rel = el.xpath("./*[local-name()='palabra']/text()")
            txt = el.xpath("./*[local-name()='texto']/text()")
            out.append({
                "id_norma": el.get("referencia") or "",
                "relacion": " ".join(str(rel[0]).split()) if rel else "",
                "texto": " ".join(str(txt[0]).split()) if txt else "",
            })
        return out

    return {
        "materias": [m for m in materias if m],
        "notas": [n for n in notas if n],
        "referencias": {
            "anteriores": _refs("anteriores", "anterior"),
            "posteriores": _refs("posteriores", "posterior"),
        },
    }


def _opening_block(boe_id: str) -> bytes | None:
    """BOE's note on the act as a whole. It stands first and without a title, and its ID is not always the same."""
    first = next(iter(_boe_index_blocks(boe_id, ttl_s=FRESH_S)), {})
    if not first.get("id") or first.get("titulo"):
        return None
    return _boe_get(f"/legislacion-consolidada/id/{boe_id}/texto/bloque/{first['id']}", "application/xml", ttl_s=FRESH_S, allow_404=True)[0]


def _write_boe_consolidated_artifact(
    a: argparse.Namespace,
    meta: dict[str, Any],
    *,
    as_of: str | None,
    block_id: str,
) -> None:
    path = f"/legislacion-consolidada/id/{a.id}/texto/bloque/{block_id}"
    xml_bytes, final_url, retrieved_at = _boe_get(path, "application/xml", ttl_s=0, allow_404=True)
    if xml_bytes is None:
        hint_s = ""
        try:
            idx_blocks = _boe_index_blocks(a.id, ttl_s=FRESH_S)
            norm_b = _normalize_boe_title(block_id)
            hints = [
                f"{b.get('id')} ({b.get('titulo')})"
                for b in idx_blocks
                if norm_b and (norm_b.replace("-", "") in _normalize_boe_title(str(b.get("id") or "")).replace("-", "") or norm_b.lstrip("a") in _normalize_boe_title(str(b.get("titulo") or "")))
            ][:5]
            if hints:
                hint_s = f" Try --article or one of: {', '.join(hints)}"
            elif re.fullmatch(r"(?:dt|df|da|dd)-?\d{1,2}", norm_b):
                hint_s = f" That is a short name and no ID: use --article {norm_b}"
        except SystemExit:
            pass
        die(f"BOE block not found: {path}.{hint_s}", EXIT_NOT_FOUND, tool=TOOL)

    act_xml = opening_xml = xml_bytes
    if meta.get("fecha_derogacion") or meta.get("vigencia_agotada") == "S" or b"fecha_caducidad=\"" in xml_bytes:
        act_xml = opening_xml = _boe_get(f"/legislacion-consolidada/id/{a.id}/texto", "application/xml", ttl_s=FRESH_S)[0] or xml_bytes
    else:
        opening_xml = _opening_block(a.id) or xml_bytes
    try:
        act_root, opening_root = etree.fromstring(act_xml), etree.fromstring(opening_xml)
    except etree.XMLSyntaxError as exc:
        die(f"BOE did not return valid XML: {exc}", EXIT_UPSTREAM, tool=TOOL)
    save_wording(a, meta, xml_bytes, act_root, final_url, retrieved_at, as_of=as_of, block_id=block_id, opening=opening_note(opening_root))


def save_wording(a: argparse.Namespace, meta: dict[str, Any], xml_bytes: bytes, act_root: Any, final_url: str, retrieved_at: str, *, as_of: str | None, block_id: str | None, opening: tuple[str, str] | None = None) -> None:
    """Save one provision, or the whole act, from XML that was fetched already. act_root: the whole act, whose dates decide when a provision was removed.
    opening: BOE's note on the whole act, where act_root does not hold it."""
    cutoff = as_of or _law._today8()
    note, repealed = opening or opening_note(act_root)
    act_status, status_text = _boe_act_status(meta, cutoff, note, repealed, block_id or "")
    act_note = "" if act_status == "in_force" else status_text
    body_text, counts = _extract_boe_xml(
        xml_bytes,
        as_of=as_of,
        all_versions=a.all_versions,
        show_removed=bool(block_id),
        act_note=act_note,
        act_starts=meta.get("fecha_vigencia") or "" if act_status == "not_yet_in_force" else "",
        act_versions=_boe_versions(act_root),
    )
    if act_note:
        info(f"WARNING: {a.id}: {act_note}" + (f"; {_TRANSITION}" if act_status == "not_in_force" else ""), tool=TOOL)
    where = f"{a.id} block {block_id}" if block_id else a.id
    if counts["removed"] and block_id:
        info(f"WARNING: {where} was removed from the act and is NOT in force; saved its last wording", tool=TOOL)
    if counts["future"]:
        info(f"WARNING: {where}: {counts['future']} block(s) not yet in force on the requested date", tool=TOOL)
    if counts["undated"]:
        info(f"WARNING: {where}: {counts['undated']} block(s) whose dates in BOE need checking; see the headings", tool=TOOL)
    if block_id:  # BOE's own warning that the words printed did not apply at once, or not to everybody
        for told in dict.fromkeys(re.findall(rf"^{re.escape(BOE_NOTE)}(T[eé]ngase en cuenta.*)", body_text, re.M)):
            info(f"WARNING: {where}: BOE says: {told[:400]}", tool=TOOL)
    if block_id and (changed := re.search(r"^### .*\[.*new wording from (\d{8})", body_text, re.M)):
        day = _law._iso_date(changed[1])
        info(f"WARNING: {where}: these words change on {day}, and a day that they set can move with it. Read the later wording too: {f'--as-of {day}' if changed[1] <= _law._today8() else '--all-versions'}", tool=TOOL)
    if not block_id and not a.all_versions:  # of a whole act only the provisions that set days: its articles change all the time
        moved = re.findall(r"^### \S+ — (Disposici[oó]n (?:final|transitoria)[^\[\n]*?) \[.*?new wording from (\d{8})", body_text, re.M | re.I)
        if moved:
            told = "; ".join(f"{title} ({_law._iso_date(day)})" for title, day in moved[:6]) + (f"; and {len(moved) - 6} more" if len(moved) > 6 else "")
            info(f"WARNING: {where}: the words of these change later, and a day that they set can move with them: {told}. Read the later wording too", tool=TOOL)

    eli = meta.get("url_eli") or ""
    html_url = meta.get("url_html_consolidada") or f"https://www.boe.es/buscar/act.php?id={a.id}"
    citation_url = f"{eli}/con" if eli and not eli.endswith("/con") else (eli or html_url)
    vig_agotada = meta.get("vigencia_agotada")
    fecha_derog = meta.get("fecha_derogacion") or ""
    actualizada = meta.get("fecha_actualizacion") or ""
    estado = _boe_field_text(meta.get("estado_consolidacion")) or ""

    header = [
        f"# {meta.get('titulo') or a.id}",
        "",
        f"- **BOE ID:** `{a.id}`" + (f" (block `{block_id}`)" if block_id else ""),
        f"- **Citation URL (ELI):** {citation_url}",
        f"- **Act status:** {status_text}" + (f"; {_TRANSITION}" if act_status == "not_in_force" else ""),
        "- **Wording:** " + ("all historical versions, NOT the law of one date" if a.all_versions else f"as of {as_of or _law._today8()}"),
        f"- **Status:** `{estado}` | **Vigencia agotada:** `{vig_agotada}`" + (f" | **Derogación:** `{fecha_derog}`" if fecha_derog else ""),
        f"- **Published:** `{meta.get('fecha_publicacion') or ''}` | **In force from:** `{meta.get('fecha_vigencia') or ''}` (a provision can start later: see its heading)",
        f"- **Last consolidated update:** `{actualizada}`",
        f"- **Fuente:** {_law.CREDITS['es_consolidated']}",
        "",
        "---",
        "",
    ]
    md = "\n".join(header) + body_text
    suffix = f"_{block_id}" if block_id else ""
    asof_s = f"_asof_{as_of}" if as_of else ("_all-versions" if a.all_versions else "")
    fname = safe_filename(f"{a.id}{suffix}{asof_s}.md")
    write_artifact(
        a.out,
        fname,
        md,
        kind="law",
        source_url=final_url,
        retrieved_at=retrieved_at,
        source_bytes=xml_bytes,
        citation_url=citation_url,
        version_or_as_of=as_of or actualizada or "latest",
        extra={
            "id": a.id,
            "jurisdiction": "es",
            "official": True,
            "consolidated": True,
            "act_status": act_status,
            "estado_consolidacion": estado or None,
            "vigencia_agotada": vig_agotada,
            "fecha_derogacion": fecha_derog or None,
            "act_dates": {name: meta[name] for name in ("fecha_publicacion", "fecha_vigencia", "fecha_derogacion", "fecha_anulacion", "vigencia_agotada") if meta.get(name)} | ({"note": note[:3000]} if note and (_REPEALED.search(note) or meta.get("fecha_derogacion") or meta.get("vigencia_agotada") == "S") else {}) | ({"repealed": repealed} if repealed else {}),
            "blocks_included": counts["included"],
            "blocks_skipped_after_as_of": counts["skipped"],
            "blocks_removed": counts["removed"],
            "blocks_undated": counts["undated"],
        },
    )


def cmd_boe_text(a: argparse.Namespace) -> None:
    if a.block and a.article:
        die("Specify either --block or --article, not both", EXIT_USAGE, tool=TOOL)
    wanted = dict.fromkeys(b.strip() for given in a.block or [] for b in given.split(",") if b.strip())
    if a.block and not wanted:
        die("--block needs the ID of a block", EXIT_USAGE, tool=TOOL)
    as_of = _law.day_asked(a.as_of) if a.as_of else None
    if as_of and a.all_versions:
        die("--all-versions prints every wording and cannot be combined with --as-of", EXIT_USAGE, tool=TOOL)
    if EU_IN_BOE.fullmatch(a.id):
        die(f"{a.id} {EU_NUMBER}", EXIT_USAGE, tool=TOOL)
    if not re.fullmatch(BOE, a.id):
        die(f"{a.id!r} is not a BOE identifier such as BOE-A-2000-323", EXIT_USAGE, tool=TOOL)
    provisions = bool(a.block or a.article)
    act = None if provisions else whole(a.id)
    meta_j = _boe_json(f"/legislacion-consolidada/id/{a.id}/metadatos", ttl_s=0, allow_404=True)[0] if provisions else None

    if act is None and meta_j is None:
        unsupported = [
            flag
            for flag, present in (
                ("--as-of", bool(as_of)),
                ("--block", bool(a.block)),
                ("--article", bool(a.article)),
                ("--all-versions", bool(a.all_versions)),
            )
            if present
        ]
        if unsupported:
            die(
                f"{a.id} is not in BOE consolidated legislation; {', '.join(unsupported)} cannot be used with the original diario publication fallback",
                EXIT_USAGE,
                tool=TOOL,
            )
        status, xml_bytes, headers, final_url = cached_get(
            BOE_DIARIO_XML,
            params={"id": a.id},
            headers={"Accept": "application/xml"},
            timeout=90.0,
            ttl_s=0,  # BOE answers "unknown document" with HTTP 200 too, so a cached answer could hide a new act
            min_interval_s=0.3,
            tool=TOOL,
        )
        if status == 404:
            die(f"BOE document not found: {a.id}", EXIT_NOT_FOUND, tool=TOOL)
        if status != 200:
            die(f"BOE diario HTTP {status} for {a.id}", EXIT_UPSTREAM, tool=TOOL)
        dmeta, body_text = _extract_boe_diario_xml(xml_bytes, a.id)
        danalisis = _extract_boe_diario_analisis(xml_bytes, a.id)
        later_refs = danalisis["referencias"]["posteriores"]
        later_changes = [
            r for r in later_refs or []
            if re.search(r"DEROGA|MODIFICA|SUPRIME|CORRECCI[OÓ]N|ANULA|NULIDAD|INCONSTITUCIONAL", f"{r['relacion']} {r['texto']}", re.I)
        ]
        info(
            f"WARNING: {a.id} has no consolidated version in BOE; saved original diario publication (not consolidated)",
            tool=TOOL,
        )
        judicial = is_judicial(dmeta)
        act_status, status_text = ("not_applicable", "a court's decision, not a law") if judicial else _boe_act_status(dmeta, _law._today8())
        if act_status not in ("in_force", "not_applicable"):
            info(f"WARNING: {a.id}: {status_text}", tool=TOOL)
        citation_url = dmeta["url_eli"] or f"https://www.boe.es/diario_boe/txt.php?id={a.id}"
        header = [
            f"# {dmeta['titulo']}",
            "",
            f"- **BOE ID:** `{a.id}`",
            f"- **Citation URL (ELI):** {citation_url}",
            f"- **Act status:** {status_text}",
            "- **Wording:** original publication, without later amendments (not consolidated)",
            f"- **Published:** `{dmeta['fecha_publicacion']}` | **Vigencia:** `{dmeta['fecha_vigencia']}` | **Vigencia agotada:** `{dmeta['vigencia_agotada']}`",
            f"- **Fuente:** {_law.CREDITS['es']}",
            "",
            "---",
            "",
        ]
        write_artifact(
            a.out,
            safe_filename(f"{a.id}_diario.md"),
            "\n".join(header) + body_text,
            kind="judgment" if judicial else "law",
            source_url=final_url,
            retrieved_at=headers[RETRIEVED_AT],
            source_bytes=xml_bytes,
            citation_url=citation_url,
            version_or_as_of="diario_original",
            extra={
                "id": a.id,
                "jurisdiction": "es",
                "official": True,
                "consolidated": False,
                "amended": None if later_refs is None else bool(later_changes),
                "act_status": act_status,
                "rango": dmeta["rango"],
                "estado_consolidacion": "original_diario",
                "fecha_publicacion": dmeta["fecha_publicacion"] or None,
                "fecha_vigencia": dmeta["fecha_vigencia"] or None,
                **({"start_in_text": dmeta["start_in_text"]} if dmeta["start_in_text"] else {}),
                "vigencia_agotada": dmeta["vigencia_agotada"] or None,
                "fecha_derogacion": dmeta["fecha_derogacion"] or None,
            },
        )
        return

    raw_meta = act.meta if act else (meta_j or {}).get("data") or {}
    meta = raw_meta[0] if (isinstance(raw_meta, list) and raw_meta and isinstance(raw_meta[0], dict)) else (raw_meta if isinstance(raw_meta, dict) else {})
    estado = _boe_field_text(meta.get("estado_consolidacion")) or ""
    if estado and estado != "Finalizado":
        info(
            f"WARNING: {a.id} consolidation status is {estado!r}; consolidated text may lag recent amendments",
            tool=TOOL,
        )

    if a.article:
        blocks = _boe_index_blocks(a.id, ttl_s=FRESH_S)
        if not blocks:
            die(f"No blocks found for {a.id}", EXIT_NOT_FOUND, tool=TOOL)
        chosen = _resolve_boe_articles(blocks, a.article, a.id)
        for blk in chosen:
            _write_boe_consolidated_artifact(a, meta, as_of=as_of, block_id=str(blk["id"]))
        return

    if act:
        save_wording(a, meta, etree.tostring(act.root), act.root, act.url, act.read_at, as_of=as_of, block_id=None)
    for block in wanted:
        _write_boe_consolidated_artifact(a, meta, as_of=as_of, block_id=block)


def cmd_boe_index(a: argparse.Namespace) -> None:
    blocks = _boe_index_blocks(a.id, ttl_s=0)
    if not blocks:
        die(f"No blocks found for {a.id}", EXIT_NOT_FOUND, tool=TOOL)
    total = len(blocks)
    for b in blocks[: a.limit]:
        print(
            json.dumps(
                {"block": b.get("id"), "titulo": b.get("titulo"), "actualizado": b.get("fecha_actualizacion")},
                ensure_ascii=False,
            ),
            flush=True,
        )
    if total > a.limit:
        info(f"showing {a.limit} of {total} blocks (use --limit {total} for all)", tool=TOOL)


def cmd_boe_meta(a: argparse.Namespace) -> None:
    part = "analisis" if a.analysis else "metadatos"
    j, final_url, retrieved_at = _boe_json(f"/legislacion-consolidada/id/{a.id}/{part}", ttl_s=0, allow_404=True)
    if j is None:
        status, xml_bytes, headers, final_url = cached_get(
            BOE_DIARIO_XML,
            params={"id": a.id},
            headers={"Accept": "application/xml"},
            timeout=90.0,
            ttl_s=0,
            min_interval_s=0.3,
            tool=TOOL,
        )
        if status == 404:
            die(f"BOE document not found: {a.id}", EXIT_NOT_FOUND, tool=TOOL)
        if status != 200:
            die(f"BOE diario HTTP {status} for {a.id}", EXIT_UPSTREAM, tool=TOOL)
        dmeta, _ = _extract_boe_diario_xml(xml_bytes, a.id)
        retrieved_at = headers[RETRIEVED_AT]
        payload = _extract_boe_diario_analisis(xml_bytes, a.id) if a.analysis else {"identificador": a.id, "consolidated": False, **dmeta}
        j = {"data": payload}
    if a.out:
        fname = safe_filename(f"{a.id}_{part}.json")
        write_artifact(a.out, fname, json.dumps(j, ensure_ascii=False, indent=2), kind="data", source_url=final_url, retrieved_at=retrieved_at)
    else:
        print(json.dumps(j.get("data", j), ensure_ascii=False, indent=2))


MAX_DAYS = 10  # gazettes read for one case: an agent once walked through six months of them


def cmd_boe_sumario(a: argparse.Namespace) -> None:
    dt = _check_date8(a.date, "date")
    case = next((d for d in (Path("."), Path("..")) if (d / "case.toml").is_file()), None)
    log = case / "sources/gazette-days.txt" if case else None
    if log:
        log.parent.mkdir(exist_ok=True)
    with manifest_lock(log.parent) if log else contextlib.nullcontext():  # two days asked for at the same time both count
        read = log.read_text(encoding="utf-8").split() if log and log.is_file() else []
        if log and dt not in read and len(read) >= MAX_DAYS and not a.more:
            die(f"{len(read)} days of the gazette were read for this case. Search the web for the title of the act instead, or add --more if you know why the next day matters", EXIT_USAGE, tool=TOOL)
        j, _, _ = _boe_json(f"/boe/sumario/{dt}", ttl_s=FRESH_S)
        items = list(_walk_boe_items(j))
        if not items:
            die(f"No BOE sumario items for {dt}", EXIT_NOT_FOUND, tool=TOOL)
        if log and dt not in read:
            log.write_text("\n".join([*read, str(dt)]) + "\n", encoding="utf-8")
    for it in items[: a.limit]:
        print(
            json.dumps(
                {
                    "id": it.get("identificador"),
                    "titulo": it.get("titulo"),
                    "pdf": _boe_field_text(it.get("url_pdf")),
                    "html": it.get("url_html"),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
