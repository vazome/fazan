"""`fazan evidence recheck`: downloads the sources of a checked answer, or of a folder, again and says what changed."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any, Iterable

from fazan import _law, passages
from fazan._http import EXIT_BLOCKED, EXIT_INTERNAL, EXIT_NOT_FOUND, EXIT_OK, EXIT_UPSTREAM, EXIT_USAGE, NO_CACHE, OWN_FAULT, Call, die, emit, run_cache, with_ctx
from fazan.eu_articles import act_articles
from fazan.quotes import MIN_QUOTE, flat, in_note, locate, locate_all
from fazan.stored import Problem, acts, jurisdiction, load_manifest, local_day, may_lack, official, read_source

TOOL = "evidence"
_MODULES = {"law": "fazan.law", "coi": "fazan.coi", "sources": "fazan.sources", "archive": "fazan.archive", "stats": "fazan.stats"}
_READONLY_SUB = {
    "sources": {"get"},
    "archive": {"fetch", "cdx"},
}


def _asked_on(record: dict[str, Any]) -> str:
    return local_day(record.get("asked_at") or record["retrieved_at"])


def _download_of(record: dict[str, Any]) -> dict[str, Any]:
    """The record of the download a text was made from by pdf-extract, or the record itself."""
    if not str(record.get("source_url")).startswith("file://"):
        return record
    pdf = Path(record["source_url"].removeprefix("file://").partition("#")[0])
    origin = load_manifest(pdf.parent).get(pdf.name)
    return {"kind_inferred": "kind" not in origin, "kind": "page", **origin} if origin else record


def _text_of(path: Path) -> str:
    """The text of a saved file without our header; "" for a PDF that cannot be read in full."""
    if path.suffix == ".pdf":
        return _law.pdf_text(path.read_bytes())
    text = path.read_text(encoding="utf-8", errors="replace")
    _, sep, after = text.partition("\n---\n")
    return after if sep and path.suffix == ".md" else text


def fresh_command(record: dict[str, Any]) -> list[str] | None:
    """The recorded read-only command without its output folder, asking for today's law if it was today's law then."""
    command = [str(c) for c in record.get("command") or []]
    if not command or command[0] not in _MODULES:
        return None
    allowed = _READONLY_SUB.get(command[0])
    if allowed is not None and (len(command) < 2 or command[1] not in allowed):
        return None
    if command[:3] == ["law", "icj", "add"]:  # it reads a file that the user saved, and would find it unchanged for ever
        return None
    then = _asked_on(record)
    out: list[str] = []
    skip = False
    for i, arg in enumerate(command):
        if skip:
            skip = False
        elif arg == "--out":
            skip = True
        elif arg.startswith("--as-of=") and arg[8:].replace("-", "") == then:
            out.append(f"--as-of={_law._today8()}")
        elif i and command[i - 1] == "--as-of" and arg.replace("-", "") == then:
            out.append(_law._today8())
        elif not arg.startswith("--out="):
            out.append(arg)
    return out


def _fetch_again(command: list[str], folder: str) -> Call:
    if command[0] == "law" and command[2:3] == ["applicable"]:
        from fazan import law

        return law.run(command[1:], out=folder, no_cache=True)
    # The other commands get a process each, which shares nothing with this one and is stopped after five minutes.
    try:
        run = subprocess.run(
            [sys.executable, "-m", _MODULES[command[0]], *command[1:], "--out", folder, "--json"],  # a receipt leaves out what is as usual
            capture_output=True,
            encoding="utf-8",
            timeout=300,
            env={**os.environ, NO_CACHE: "1", "PYTHONPATH": str(Path(__file__).resolve().parent.parent)},
        )
        rows = [json.loads(line) for line in run.stdout.splitlines() if line.startswith("{")]
    except (subprocess.TimeoutExpired, ValueError) as exc:
        return Call(code=EXIT_UPSTREAM, error=type(exc).__name__)
    said = run.stderr.strip().splitlines()
    if run.returncode == 1 and "Traceback (most recent call last):" in said:
        return Call(said=said, code=EXIT_INTERNAL, error=f"{OWN_FAULT}: {said[-1]}")
    return Call(rows, said, run.returncode, (said or [f"exit {run.returncode}"])[-1] if run.returncode else "")


def _not_rechecked(again: Call) -> dict[str, Any]:
    why = again.error or (again.said or ["the command worked, but gave no such file this time"])[-1]
    return {"state": "not_rechecked", "why": why, **({"internal_error": True} if again.code == EXIT_INTERNAL else {})}


def _finish(rows: list[dict[str, Any]]) -> None:
    """The exit code. A row that is "skipped" is no failure, for a row beside it is checked in its place."""
    states = {row["state"] for row in rows}
    if "changed" in states:
        raise SystemExit(EXIT_BLOCKED)
    raise SystemExit(EXIT_INTERNAL if any(row.get("internal_error") for row in rows) else EXIT_UPSTREAM if "not_rechecked" in states else EXIT_OK)


def standing(body: str, line: int) -> dict[str, Any]:
    """The act, the provision and the part of a saved text that a line stands in."""
    p = passages.at(passages.read(body), line)
    provision = p.provision or next((number for number, (a, b) in act_articles(body).items() if a <= line < b), "")
    return {"act": p.act, "provision": provision, "rule": p.rule}


def _moved(body: str, at: dict[str, Any], today: str) -> bool:
    """Whether words that are still in the text no longer stand in the provision, or under the date, they were checked for."""
    parts, day = passages.read(body), today if at["day"] == "today" else at["day"]
    dated = any(p.days for p in parts)  # only a comparison has the wordings of several dates
    for line in locate_all(body, at["quote"], allow_short=True):
        here = standing(body, line)
        if all(here[k] == at[k] for k in ("act", "provision", "rule")) and (not dated or not day or day in passages.at(parts, line).days):
            return False
    return True


def _in_a_note(body: str, quote: str) -> bool:
    return any(in_note(note, quote) for p in passages.read(body) for note in p.notes)


def _in_the_text(body: str, quote: str) -> bool:
    try:
        locate(body, quote, allow_short=len(flat(quote)) < MIN_QUOTE)
    except Problem:
        return False
    return True


def _compare(record: dict[str, Any], quotes: list[str], old_body: str, folder: str, *, placed: Iterable[dict[str, Any]] = (), prefetched: Call | None = None) -> dict[str, Any]:
    if record.get("source_url") == "fazan://deadline":
        from fazan import deadline as deadline_mod

        recomp = deadline_mod.recompute_record(record)
        if recomp is None:
            return {"state": "not_rechecked", "why": "deadline calculation record lacks valid parameters or uses an older edition: rerun `fazan deadline`"}
        changes = []
        if recomp["last_day"] != record.get("deadline"):
            changes.append(f"deadline: {record.get('deadline')} -> {recomp['last_day']}")
        if recomp["grace_day"] != record.get("grace_day"):
            changes.append(f"grace_day: {record.get('grace_day')} -> {recomp['grace_day']}")
        if changes:
            return {"state": "changed", "changes": changes}
        return {"state": "same", "note": "local deadline calculation recomputed and unchanged"}
    if record.get("version_or_as_of") == "applicable" and record.get("edition") != passages.edition(jurisdiction(record)):
        return {"state": "changed", "changes": ["the comparison was made by an older version of this tool, which could miss rules and judgments: compare again"]}
    text, record = record, _download_of(record)  # `text` is another file than the download when pdf-extract made it
    extracted = text["file"] != record["file"]
    command = fresh_command(record)
    if command is None:
        return {"state": "not_rechecked", "why": f"no read-only command that can be replayed ({' '.join((record.get('command') or ['unknown'])[:2])})"}
    again = prefetched or _fetch_again(command, folder)
    if again.code:
        return _not_rechecked(again)
    suffix = Path(record["file"]).suffix
    stem = re.sub(r"_asof_\d{8}", "", record["file"])
    same_text = lambda r: r.get("celex") and record.get("celex") and acts(r) & acts(record) and r.get("lang") == record.get("lang")  # noqa: E731
    same_suffix = [r for r in again.records if Path(r["path"]).suffix == suffix]
    same_kind = [r for r in same_suffix if r.get("citation_url") == record.get("citation_url") or same_text(r)]
    exact = [r for r in same_kind if re.sub(r"_asof_\d{8}", "", Path(r["path"]).name) == stem]
    if not (exact or same_kind):
        # Fallback to filename stem match even if upstream citation_url switched (e.g., UN ODS <-> OHCHR TBDB).
        exact = [r for r in same_suffix if re.sub(r"_asof_\d{8}", "", Path(r["path"]).name) == stem]
    if not (exact or same_kind):
        return _not_rechecked(again)
    new = (exact or same_kind)[0]
    same_file = extracted and new.get("sha256") == text["source_sha256"]  # the PDF is the one we extracted from
    body = old_body if same_file else _text_of(Path(new["path"]))
    if not body.strip():
        return {"state": "not_rechecked", "why": f"{Path(new['path']).name} came back without readable text"}
    then = _asked_on(record)
    if str(record.get("version_or_as_of")) == then and str(new.get("version_or_as_of")) == _law._today8():
        record = {**record, "version_or_as_of": new["version_or_as_of"]}  # today's law both times: only the day moved
    said = lambda value: None if value == [] else value  # noqa: E731 - older records leave out what is empty
    changes = [
        f"{k}: {record.get(k)} -> {new.get(k)}"
        for k in ("act_status", "status_in_open_data", "estado_consolidacion", "decision", "doubts", "changing_acts", "gaps", "celex", "amended", "identity", "language_fallback", "adopted_date", "published_date", "version_or_as_of")
        if said(record.get(k)) != said(new.get(k))
    ]
    if official(record) != official(new):
        changes.append(f"official: {official(record)} -> {official(new)}")
    if record.get("kind", new.get("kind")) != new.get("kind") and not (record.get("kind_inferred") and record["kind"] == "page"):
        changes.append(f"kind: {record['kind']} -> {new.get('kind')}")
    if body.count(passages.ANNULLED) > old_body.count(passages.ANNULLED):
        changes.append("new ANNULLED IN PART heading added")
    listed = lambda r: [c["celex"] for c in r.get("corrigenda") or []]  # noqa: E731
    changes += [f"new corrigendum {c}" for c in listed(new) if c not in listed(record)]
    before, now = (r.get("unmerged_changes", []) for r in (record, new))  # None: the search for them failed
    if may_lack(new):
        changes += [f"this text may lack a change: {told}" for told in may_lack(new) if told not in may_lack(record)]
    elif now != before:
        changes.append("the search for amendments failed this time; run the recheck again" if now is None else f"amendments this text does not hold: {before} -> {now}")
    if new.get("corrigenda", []) is None and record.get("corrigenda") is not None:
        changes.append("the search for corrigenda failed this time; run the recheck again")
    for quote in quotes:
        if _in_the_text(body, quote):
            continue
        if not _in_a_note(body, quote):
            changes.append(f"the quoted words are gone: {quote[:80]!r}")
        elif not _in_a_note(old_body, quote) or _in_the_text(old_body, quote):  # else it was quoted from the note, with `#annulment`
            changes.append(f"the quoted words are no longer in the law, only in a note by the editors: {quote[:80]!r}")
    if not extracted:  # a text made from a PDF has no provisions
        changes += [
            f"the quoted words no longer stand in {at['provision'] or 'the same place'}{' for ' + at['day'] if at['day'] else ''}, only elsewhere in the text: {at['quote'][:80]!r}"
            for at in placed
            if _in_the_text(body, at["quote"]) and _moved(body, at, _law._today8())
        ]
    if changes:
        return {"state": "changed", "changes": changes, "now": body[:1500] if len(body) < 20000 else None}
    upcoming = sorted(set(re.findall(r"new wording from (\d{8})", body)))
    dated = lambda t: flat(re.sub(rf"^{passages.SECTION}\d{{8}} \(today\)$", "", t, flags=re.M))  # noqa: E731
    if extracted and not same_file:
        return {"state": "text_changed_elsewhere", "note": "the PDF is another file now, in which the quoted words still stand; extract it again" if quotes else "the PDF is another file now; extract it again", "new_wording_from": []}
    if dated(old_body) != dated(body):
        return {"state": "text_changed_elsewhere", "note": "the quoted words still stand; read the rest again" if quotes else "the source text changed; read it again", "new_wording_from": upcoming}
    return {"state": "same", "new_wording_from": upcoming}


def _recheck_directory(folder: Path) -> None:
    manifest = load_manifest(folder)
    if not manifest:
        die(f"no manifest records found in {folder}", EXIT_NOT_FOUND, tool=TOOL)
    with tempfile.TemporaryDirectory() as tmp:
        # Deduplicate replay commands across files in the manifest
        cmds: dict[tuple[str, ...], str] = {}
        for fname, rec in manifest.items():
            cmd = fresh_command(_download_of(rec))
            if cmd:
                cmds.setdefault(tuple(cmd), str(Path(tmp) / f"c{len(cmds)}"))
        for out_dir in cmds.values():
            Path(out_dir).mkdir(parents=True, exist_ok=True)

        with run_cache(), ThreadPoolExecutor(4) as pool:
            fetched = dict(zip(cmds, pool.map(with_ctx(lambda item: _fetch_again(list(item[0]), item[1])), cmds.items())))

        rows = []
        for fname, rec in manifest.items():
            path = folder / fname
            try:
                if path.suffix not in (".md", ".txt", ".csv", ".json", ".xml"):
                    if not path.is_file():
                        raise Problem(f"{path} does not exist")
                    if hashlib.sha256(path.read_bytes()).hexdigest() != rec["sha256"]:
                        raise Problem(f"{path} was changed after the download")
                    cmd = fresh_command(rec)
                    if rec.get("made_on_request"):  # with the time printed in it, so it is another file each time
                        beside = [f for f, r in manifest.items() if r.get("citation_url") == rec.get("citation_url") and not r.get("made_on_request")]
                        row = {"state": "skipped", "why": f"the office makes this file anew for each request: {beside[0]} is the one to compare"} if beside else {"state": "not_rechecked", "why": "the office makes this file anew for each request, and the folder has no text of the same record to compare"}
                    elif cmd is None:
                        row = {"state": "not_rechecked", "why": f"no read-only command that can be replayed ({' '.join((rec.get('command') or ['unknown'])[:2])})"}
                    else:
                        again = fetched.get(tuple(cmd)) or Call(code=EXIT_UPSTREAM, error="not fetched")
                        found = [] if again.code else again.records
                        same_bin = [r for r in found if Path(r["path"]).name == fname] or [r for r in found if Path(r["path"]).suffix == path.suffix and r.get("citation_url") == rec.get("citation_url")]
                        if not same_bin:
                            row = _not_rechecked(again)
                        elif same_bin[0].get("sha256") == rec["sha256"]:
                            row = {"state": "same", "note": "directory audit: binary file hash unchanged"}
                        else:
                            row = {"state": "changed", "changes": ["file content hash changed"]}
                    row = {**row, "last_read": rec["retrieved_at"], "quotes_checked": False}
                else:
                    body, checked_rec = read_source(path)
                    cmd = fresh_command(_download_of(checked_rec))
                    row = _compare(checked_rec, [], body, tmp, prefetched=fetched.get(tuple(cmd)) if cmd else None)
                    if row["state"] == "text_changed_elsewhere":
                        row = {**row, "state": "changed", "changes": ["source text changed"]}
                    row = {**row, "last_read": checked_rec["retrieved_at"], "quotes_checked": False, "note": row.get("note") or "directory audit: source status and text checked; quoted passages not checked"}
            except Problem as exc:
                row = {"state": "not_rechecked", "why": str(exc), "quotes_checked": False}
            rows.append(row)
            emit({"file": fname, **row})
    _finish(rows)


def cmd_recheck(a: argparse.Namespace) -> None:
    target = Path(a.target)
    if target.is_dir():
        return _recheck_directory(target)
    if not target.is_file():
        die(f"{target} does not exist: write and check the answer first", EXIT_NOT_FOUND, tool=TOOL)
    check_file = target.with_suffix(".check.json")
    if not check_file.is_file():
        die(f"{check_file} not found; run `fazan evidence verify {target}` first", EXIT_USAGE, tool=TOOL)
    try:
        meta = json.loads(check_file.read_text(encoding="utf-8"))
        deps = meta["dependencies"]
        expected_sha = meta["answer_sha256"]
    except (OSError, ValueError, KeyError) as exc:
        die(f"cannot read {check_file}: {exc}", EXIT_USAGE, tool=TOOL)
    if meta.get("result") != "passed":
        die(f"{check_file} recorded result={meta.get('result')!r}; fix problems and run `fazan evidence verify {target}` first", EXIT_BLOCKED, tool=TOOL)
    current_sha = hashlib.sha256(target.read_bytes()).hexdigest()
    if current_sha != expected_sha:
        die(f"{target} changed since last verify; run `fazan evidence verify {target}` first", EXIT_BLOCKED, tool=TOOL)
    if not deps:
        die("no checked sources to recheck", EXIT_NOT_FOUND, tool=TOOL)

    base = target.parent
    review_meta = meta.get("review") or {}
    if review_meta.get("required") or review_meta.get("ok"):
        from fazan import review as review_mod

        rf = review_meta.get("review_file")
        rpath = (Path(rf) if Path(rf).is_absolute() else (base / rf)) if rf else (base / review_mod.REVIEW_FILE)
        ctx = review_mod.context_digest(base, deps)
        rev = review_mod.validate_review(target, rpath, answer_sha=current_sha, context_sha=ctx)
        if not rev["ok"]:
            die(f"second-reader review is no longer valid ({'; '.join(rev['problems'])}); re-run `fazan check --require-review`", EXIT_BLOCKED, tool=TOOL)
        if review_meta.get("review_sha256") and rev.get("review_sha256") != review_meta.get("review_sha256"):
            die(f"{rpath.name} changed since last check; re-run `fazan check --require-review`", EXIT_BLOCKED, tool=TOOL)

    def one(dep: dict[str, Any]) -> dict[str, Any]:
        try:
            body, record = read_source(base / dep["file"])
            if dep.get("sha256") and record.get("sha256") != dep["sha256"]:
                return {
                    "state": "changed",
                    "changes": [f"source file was replaced after verify ({dep['sha256'][:12]} -> {str(record.get('sha256'))[:12]}); run `fazan evidence verify {target}` again"],
                    "last_read": record["retrieved_at"],
                    "quotes_checked": False,
                }
            with tempfile.TemporaryDirectory() as folder:
                row = _compare(record, dep.get("quotes") or [], body, folder, placed=dep.get("placed") or [])
                return {**row, "last_read": record["retrieved_at"], "quotes_checked": bool(dep.get("quotes")) and row["state"] != "not_rechecked"}
        except Problem as exc:
            return {"state": "not_rechecked", "why": str(exc), "quotes_checked": False}

    rows = []
    with run_cache(), ThreadPoolExecutor(4) as pool:
        for dep, row in zip(deps, pool.map(with_ctx(one), deps)):
            rows.append(row)
            emit({"file": dep["file"], **row})
    _finish(rows)
