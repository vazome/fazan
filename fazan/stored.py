"""Files saved by the tools and the record each one has in `manifest.jsonl`."""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Iterable
from urllib.parse import urlsplit

from fazan._http import KINDS, MANIFEST, MANIFEST_LOCK, info, manifest_lock
from fazan.act import PLACES, numbers, recognise

_JUDICIAL_TITLE = re.compile(
    r"^(?:#\s*)?(?:(?:Pleno|Sala)\b[^.\n]{0,60}\.\s*)?"
    r"(?:Sentencia|Auto|Providencia|Declaraci[oó]n (?:del Pleno )?del Tribunal|Cuesti[oó]n de inconstitucionalidad|Recurso de inconstitucionalidad|Conflicto)\b",
    re.I,
)
# Where law and judgments come from, for a comparison and for a record that does not say whether its source is the official one.
_OFFICIAL_HOSTS = (".boe.es", ".europa.eu", ".gencat.cat", ".coe.int", ".tribunalconstitucional.es", *(host for c in PLACES.values() for host in c.hosts))


class Problem(Exception):
    """Why verification is blocked."""


def load_manifest(folder: Path) -> dict[str, dict[str, Any]]:
    """Newest record per file name."""
    records: dict[str, dict[str, Any]] = {}
    try:
        lines = (folder / MANIFEST).read_text(encoding="utf-8").split("\n")
    except OSError:
        return records
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            if isinstance(row, dict) and "file" in row:
                records[row["file"]] = row
        except (ValueError, KeyError, TypeError):
            continue
    return records


def court_kind(celex: str) -> str:
    """What a document of the EU Court's sector 6 is: a decision of the Court, or an Advocate General's opinion or a notice."""
    return "judgment" if re.match(r"6\d{4}(?:[CTF][JO]|C[VX])", celex) else "document"


def _wrong_kind(record: dict[str, Any]) -> str:
    """Why the kind a record states cannot be true, or ""."""
    kind, celex = record["kind"], str(record.get("celex") or "")
    named = recognise(celex or str(record.get("id")))
    if named and record.get("jurisdiction", named.jurisdiction) != named.jurisdiction:
        return f"it says that this is law of {record['jurisdiction']!r}, but {named.id} is a number of {named.jurisdiction!r}"
    if kind not in KINDS:
        return f"{kind!r} is not a kind of file"
    if (kind == "comparison") != (record.get("version_or_as_of") == "applicable"):
        return f"it says {kind!r}, but {'no' if kind == 'comparison' else 'a'} comparison was recorded"
    if (kind == "corrigendum") != ("R(" in celex):
        return f"it says {kind!r}, but the number is {celex or 'missing'}"
    if kind in ("law", "comparison", "corrigendum") or record.get("act_status", "not_applicable") == "not_applicable":
        return ""
    if kind == "judgment" and not celex and not record.get("consolidated") and re.match(r"Sentencia|Auto|Providencia|Declaraci[oó]n", str(record.get("rango") or "Sentencia")):
        return ""
    return f"it says {kind!r}, but the act has a status ({record['act_status']}), so it is a law"


def kind_of(record: dict[str, Any], text: str) -> str:
    """What a file is. Records written before each one said so are read by the fields they have."""
    if "kind" in record:
        if wrong := _wrong_kind(record):
            raise Problem(f"the download record of {record.get('file', 'this file')} contradicts itself: {wrong}. Fetch it again")
        return record["kind"]
    if record.get("version_or_as_of") == "applicable":
        return "comparison"
    if "celex" in record:
        if "R(" in record["celex"]:
            return "corrigendum"
        return "law" if record.get("act_status") != "not_applicable" else court_kind(record["celex"])
    if "act_status" in record:
        judicial = record.get("consolidated") is False and _JUDICIAL_TITLE.search(text.lstrip())
        return "judgment" if judicial else "law"
    return "page"


def jurisdiction(record: dict[str, Any]) -> str:
    """Whose law a file holds: es, eu, or the code of a country or US state in `act.PLACES`. "" when nothing says so. Older records tell it by the number of the act."""
    if "jurisdiction" in record:
        return record["jurisdiction"] or ""
    named = recognise(str(record.get("celex") or record.get("id")))
    return named.jurisdiction if named else "eu" if record.get("celex") else "es" if record.get("dogc") else ""


def official(record: dict[str, Any]) -> bool | None:
    """Whether a file comes from the official source. None: nothing says so. Older records tell it by their address."""
    if "official" in record:
        return record["official"]
    host = urlsplit(str(record.get("source_url"))).hostname or ""
    return True if f".{host}".endswith(_OFFICIAL_HOSTS) else None


def gap_id(text: str) -> str:
    """The name under which an answer says how a gap was closed or told."""
    return "gap-" + hashlib.sha256(text.encode()).hexdigest()[:6]


def completeness(missing: Iterable[str] = (), *, may_lack: Iterable[str] = (), failed: bool = False) -> dict[str, Any]:
    """What the record of a law text says on changes that its words do not hold, for `evidence` to read. One of four things:

    nothing given: they were looked for and there are none. The text can be quoted.
    missing: changes in force that the text does not hold. The act that made them has to be quoted.
    may_lack: the publisher is some days behind, or a change is known without a day of its start. The answer has to tell each one, by its `gap_id`.
    failed: the search for changes failed, or the source is behind more than it should be. The text has to be fetched again.

    An older version of the program knows the first two and the last; it takes `may_lack` for the last, and blocks."""
    missing, may_lack = list(dict.fromkeys(missing)), list(dict.fromkeys(may_lack))
    if missing:
        return {"unmerged_changes": missing}
    if failed or not may_lack:
        return {"unmerged_changes": None if failed else []}
    for told in may_lack:
        info(f"OPEN POINT to tell in the answer, with #{gap_id(told)} in a link to this file: {told}", tool="law")
    return {"unmerged_changes": None, "may_lack": may_lack}


def may_lack(record: dict[str, Any]) -> list[str]:
    """The open points on newer changes that an answer has to tell when it quotes this text."""
    return list(record.get("may_lack") or []) if changes_missing(record) is None else []


def changes_missing(record: dict[str, Any]) -> list[str] | None:
    """The changes that a text is known not to hold. None: nothing says whether it lacks any, but `may_lack` can say why. BOE says it with the state of its
    text, which `evidence` tells, and older records left out an empty list."""
    says_nothing = "jurisdiction" in record and "estado_consolidacion" not in record
    return record.get("unmerged_changes", None if says_nothing else [])


def read_source(path: Path) -> tuple[str, dict[str, Any]]:
    """The text below the header we wrote, and the record of its download."""
    if path.name.casefold() == MANIFEST_LOCK:
        raise Problem(f"{path} is an internal lock file")
    if not path.is_file():
        raise Problem(f"{path} does not exist")
    with manifest_lock(path.parent):
        record = load_manifest(path.parent).get(path.name)
        raw = path.read_bytes()
    if record is None:
        raise Problem(f"{path} has no download record; fetch it with law, coi, sources, archive, stats or pdf-extract")
    if "retrieved_at" in record and not record["retrieved_at"]:
        raise Problem(f"the download record of {path} does not say when it was read: fetch it again")
    if hashlib.sha256(raw).hexdigest() != record["sha256"]:
        raise Problem(f"{path} was changed after the download")
    if path.suffix not in (".md", ".txt", ".csv", ".json", ".xml"):
        raise Problem(f"{path.name} is not a text file; extract its text first (pdf-extract) and quote that")
    text = raw.decode("utf-8", "replace").replace("\r\n", "\n")
    _, sep, body = text.partition("\n---\n")
    record |= {"kind": kind_of(record, text), "kind_inferred": "kind" not in record, "title_line": text.partition("\n")[0]}
    return (body if sep and path.suffix == ".md" else text), record


def acts(record: dict[str, Any]) -> set[str]:
    """The act a stored text belongs to, by base number."""
    return numbers(str(record.get("celex") or record.get("id")))


def local_day(stamp: str) -> str:
    """The calendar day of a recorded moment here, as YYYYMMDD: "today" is asked by the local calendar, moments are kept in UTC."""
    moment = datetime.fromisoformat(stamp)
    return (moment.astimezone() if moment.tzinfo else moment).strftime("%Y%m%d")


def day_of(record: dict[str, Any]) -> str:
    """The day the source answered. A comparison says itself which day it called today, whatever clock reads it later."""
    return record.get("today") or local_day(record["retrieved_at"])
