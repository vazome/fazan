"""What the screen shows of a saved file: one line of JSON with its path, state, number, date, language and address, and whatever is not as usual.

The whole record stands in `manifest.jsonl`, and `--json` prints it. A field is left out only when it is named here and has the value named here,
so that a new field, or a value that nobody thought of, is always shown."""
from __future__ import annotations

from contextlib import suppress
from datetime import datetime, timezone
import os
import re
import sys
from typing import Any, Callable

# Of no use to a reader. `credit` stands in the head of a text.
_FOR_THE_MANIFEST = frozenset({"source_url", "sha256", "source_sha256", "record_sha256", "decisions_sha256", "bytes", "format", "derived_from", "retrieved_at"})
_EXPECTED: dict[str, Callable[[Any], bool]] = {
    "kind": lambda v: v == "law",
    "official": lambda v: v is True,
    "jurisdiction": lambda v: isinstance(v, str) and bool(v),  # the number of the act says it. None: nobody knows whose law this is
    "identity": lambda v: v == "confirmed",
    "consolidated": lambda v: v is True,
    "estado_consolidacion": lambda v: v == "Finalizado",
    "vigencia_agotada": lambda v: v == "N",
    "fecha_derogacion": lambda v: v is None,
    "blocks_included": lambda v: isinstance(v, int) and v > 0,
    "blocks_skipped_after_as_of": lambda v: v == 0,
    "blocks_removed": lambda v: v == 0,
    "blocks_undated": lambda v: v == 0,
    "gaps": lambda v: v == [],
    "told_later": lambda v: v == [],
    "unmerged_changes": lambda v: v == [],
    "corrigenda": lambda v: isinstance(v, list) and all(c.get("listed_in_text") for c in v),  # the text holds them
    "language_fallback": lambda v: v is None,
    "requested_as_of": lambda v: v is None,
    "article": lambda v: v is None,
}
BEGIN = 110  # characters of a warning that stands above in full
_FIRST = ("path", "act_status", "identity", "official")
_LAST = ("citation_url",)

said: list[str] = []  # the warnings of this run that no receipt has counted yet


def note(line: str) -> None:
    if "WARNING:" in line or "OPEN POINT" in line:
        said.append(line)


def one_screen() -> bool:
    """Whether warnings and receipts go to the same place, so that a reader of one has the other."""
    with suppress(OSError, ValueError, AttributeError):
        out, err = os.fstat(sys.stdout.fileno()), os.fstat(sys.stderr.fileno())
        return (out.st_dev, out.st_ino) == (err.st_dev, err.st_ino)
    return False


def _expected(key: str, value: Any, record: dict[str, Any]) -> bool:
    if key == "credit":
        return str(record["path"]).endswith(".md")
    if key == "act_status":  # a judgment or a report is no law, and has no such state
        return value == "not_applicable" and record.get("kind") != "law"
    if key == "amended":  # a text as it was first published says nothing of its changes; a consolidated one holds them
        published = record.get("version_or_as_of") in ("base_act_as_published", "diario_original")
        return value is False or not published and (value is True or not record.get("requested_as_of"))
    return key in _EXPECTED and _EXPECTED[key](value)


def _old(record: dict[str, Any]) -> bool:
    """Whether the text was fetched on an earlier day and comes from the cache."""
    with suppress(ValueError):
        return datetime.fromisoformat(record["retrieved_at"]).date() != datetime.now(timezone.utc).date()
    return True


def _begin(line: str, record: dict[str, Any]) -> str:
    told = re.sub(r"^\[\w+\] WARNING: ", "", line)
    for name in (record.get("id"), record.get("celex")):
        told = told.removeprefix(f"{name}: ")
    return told if len(told) <= BEGIN else f"{told[:BEGIN].rsplit(' ', 1)[0]} ..."


def short(record: dict[str, Any]) -> dict[str, Any]:
    """The receipt of a record. Of warnings printed just above on the same screen it has the first words, because
    many read only the last line; when they went elsewhere, they stand here in full."""
    shown = {k: v for k, v in record.items() if k not in _FOR_THE_MANIFEST and not _expected(k, v, record)}
    if _old(record):
        shown["retrieved_at"] = record["retrieved_at"]
    if "corrigenda" in shown and isinstance(shown["corrigenda"], list):
        shown["corrigenda"] = [c for c in shown["corrigenda"] if not c.get("listed_in_text") and not any(str(c.get("celex") or c.get("id")) in line for line in said)]
        if not shown["corrigenda"]:
            del shown["corrigenda"]
    told_here = {}
    if one_screen():
        told_here = {"warnings_above": [_begin(line, record) for line in dict.fromkeys(said)]} if said else {}
        for key in ("gaps", "unmerged_changes", "may_lack"):
            if isinstance(shown.get(key), list):
                shown[key] = [told for told in shown[key] if not any(str(told) in line for line in said)]
                if not shown[key] and record[key]:
                    del shown[key]
    elif said:
        known = [str(told) for key in ("gaps", "unmerged_changes", "may_lack") for told in record.get(key) or []]
        if more := [line for line in dict.fromkeys(said) if not any(told in line for told in known)]:
            told_here = {"warnings": more}
    said.clear()
    first = {k: shown.pop(k) for k in _FIRST if k in shown}
    last = {k: shown.pop(k) for k in _LAST if k in shown}
    return {**first, **told_here, **shown, **last}
