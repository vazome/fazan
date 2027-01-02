"""`fazan setup` links agent skills; `fazan doctor` checks dependencies, network access, and optional keys."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import contextlib
import hashlib
from importlib.metadata import version
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
from typing import Iterator

import httpx

from fazan import cl, fr, stats_bea, stats_census, stats_fred, stats_national, trademark, us_lower, us_states_ny
from fazan._http import EXIT_BLOCKED, EXIT_OK, cache_dir, certificate_fault, make_client, repo_root
from fazan._law import has_pdftotext

SITES = {"Spain": "https://www.boe.es/robots.txt", "EU": "https://publications.europa.eu/robots.txt", "UK": "https://www.legislation.gov.uk/robots.txt", "Human rights court": "https://hudoc.echr.coe.int/robots.txt"}
ARCHIVE_KEYS = ("IA_S3_ACCESS_KEY", "IA_S3_SECRET_KEY")
NETWORK_FIX = "check your connection. In Codex, add to ~/.codex/config.toml under [sandbox_workspace_write]: network_access = true"
KEYS = "Optional API keys"
Finding = tuple[str, str, str, str]  # group, state, what was found, how to fix it. Only MISSING makes the exit code 1


def _skills() -> list[Path]:
    """The instructions packed with the command, or those of the repository when it runs from there."""
    packed = Path(__file__).resolve().parent / "skills"
    return sorted((packed if packed.is_dir() else repo_root() / ".agents" / "skills").glob("fazan*"))


def _places() -> list[Path]:
    """Where agents look for skills: Codex and others in ~/.agents, Claude Code in its own folder."""
    home = Path.home()
    return [home / ".agents" / "skills", *([home / ".claude" / "skills"] if (home / ".claude").is_dir() else [])]


CHEAP = "gpt-6-luna"  # what the helper runs on in Codex; in Claude Code its own file says it


def helper_files() -> dict[str, str]:
    """The helper agents, in the form of each program that can start them: {path below the home folder: content}. One does the research on a cheap
    model and in a context of its own, so that the agent the user talks to reads only the result. The other is a strong model that sees only a
    question and the answer found, and says whether another rule is nearer. In Codex the model that the user talks to does that."""
    packed = Path(__file__).resolve().parent / "agents"
    texts = {file.stem: file.read_text(encoding="utf-8") for file in (packed if packed.is_dir() else repo_root() / ".agents" / "agents").glob("fazan-*.md")}
    _, head, body = texts["fazan-researcher"].split("---\n", 2)
    told = dict(line.split(": ", 1) for line in head.splitlines())
    # In Codex the model that started the helper judges its work, and there is no other agent to ask.
    body = "\n\n".join(part for block in body.split("\n\n") if (part := re.sub(r"(?ms)^(?:\d+\. )?No (?:answer|result)[^\n]* without the judge.*\Z", "", block).strip("\n")))
    body = re.sub(r" A list needs no judge\.|: the only agent you may start is `fazan-judge`, which looks nothing up", "", body)
    codex = "".join(f"{name} = {json.dumps(value, ensure_ascii=False)}\n" for name, value in (("name", told["name"]), ("description", told["description"]), ("model", CHEAP), ("model_reasoning_effort", told["effort"]), ("developer_instructions", body.strip())))
    return {**{f".claude/agents/{name}.md": text for name, text in sorted(texts.items())}, ".codex/agents/fazan-researcher.toml": codex}


def _setup_helper(remove: bool) -> None:
    for name, content in helper_files().items():
        file = Path.home() / name
        if not file.parents[1].is_dir():  # that program is not here
            continue
        ours = file.is_file() and re.search(r"fazan quotes|the agent fazan-researcher", file.read_text(encoding="utf-8"))
        if file.exists() and not ours:
            print(f"LEFT ALONE: {file} is your own")
        elif remove:
            file.unlink(missing_ok=True)
            print(f"Removed {file}")
        else:
            file.parent.mkdir(exist_ok=True)
            file.write_text(content, encoding="utf-8")
            print(f"Wrote {file}")


_COPY_MARK = ".fazan-skill-copy"


def _skill_hash(folder: Path) -> str | None:
    """Recognise an unchanged copy even after the installed version of Fazan changes."""
    digest = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        if path == folder / _COPY_MARK:
            continue
        if path.is_symlink() or path.is_junction() or not (path.is_dir() or path.is_file()):
            return None
        name = path.relative_to(folder).as_posix()
        digest.update((name + "\0").encode("utf-8"))
        digest.update(hashlib.sha256(path.read_bytes()).digest() if path.is_file() else b"/")
    return digest.hexdigest()


def _is_skill_copy(folder: Path) -> bool:
    mark = folder / _COPY_MARK
    return (not folder.is_symlink() and not folder.is_junction() and not mark.is_symlink() and mark.is_file()
            and mark.read_text(encoding="utf-8", errors="replace") == _skill_hash(folder))


def _copy_skill(skill: Path, dest: Path, *, replace: bool) -> None:
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        staged = Path(temp) / "new"
        shutil.copytree(skill, staged)
        digest = _skill_hash(staged)
        if digest is None:
            raise OSError(f"cannot copy the skill at {skill}")
        (staged / _COPY_MARK).write_text(digest, encoding="utf-8")
        previous = Path(temp) / "old"
        if replace:
            dest.rename(previous)
        try:
            staged.rename(dest)
        except OSError:
            if replace:
                previous.rename(dest)
            raise


def cmd_setup(a: argparse.Namespace) -> None:
    code = EXIT_OK
    for place in _places():
        for skill in _skills():
            link = place / skill.name
            copied = _is_skill_copy(link)
            if link.exists() and not link.is_symlink() and not copied:
                print(f"LEFT ALONE: {link} is your own directory, not a Fazan symlink. Rename or move it, then run fazan setup again.")
                code = EXIT_BLOCKED
                continue
            if a.remove:
                if copied:
                    shutil.rmtree(link)
                    print(f"Removed {link}")
                elif link.is_symlink():
                    link.unlink()
                    print(f"Removed {link}")
                else:
                    print(f"Not linked {link}")
                continue
            if copied:
                if _skill_hash(link) == _skill_hash(skill):
                    print(f"Unchanged {link}")
                else:
                    _copy_skill(skill, link, replace=True)
                    print(f"Updated copy at {link}")
                continue
            if link.is_symlink() and link.resolve() == skill.resolve():
                print(f"Unchanged {link}")
                continue
            link.unlink(missing_ok=True)  # an old symlink may point to an earlier Python install
            place.mkdir(parents=True, exist_ok=True)
            try:
                link.symlink_to(skill, target_is_directory=True)
            except OSError as exc:
                if getattr(exc, "winerror", None) not in (5, 1314):
                    raise
                _copy_skill(skill, link, replace=False)
                print(f"Copied {link}: Windows did not allow a link")
            else:
                print(f"Linked {link}")
    _setup_helper(a.remove)
    if not a.remove:
        print("\nRestart your agent session to pick up the skills, then run `fazan doctor` (in your terminal and inside your agent).")
    raise SystemExit(code)


def _cache() -> Finding:
    said = io.StringIO()
    try:
        with contextlib.redirect_stderr(said):
            return "Environment", "OK", f"cache folder {cache_dir()}", ""
    except SystemExit:
        folder = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "fazan"
        return "Environment", "MISSING", f"cache folder {folder} is not writable", f'make it writable. In Codex, add to ~/.codex/config.toml under [sandbox_workspace_write]: writable_roots = ["{folder.as_posix()}"]'


def _site(name: str) -> Finding:
    host = httpx.URL(SITES[name]).host
    try:
        with make_client(timeout=20.0) as client:
            client.get(SITES[name])  # any answer shows that the site can be reached
        return "Official sources", "OK", f"{name} ({host})", ""
    except httpx.HTTPError as exc:
        if fault := certificate_fault(exc, host):
            return "Official sources", "MISSING", f"{name} ({host}): its certificate was not accepted", fault
        return "Official sources", "MISSING", f"{name} ({host}) unreachable ({type(exc).__name__})", NETWORK_FIX


def _pdf() -> Finding:
    if has_pdftotext():
        return "Environment", "OK", "pdftotext (PDF text extraction)", ""
    return "Environment", "OPTIONAL", "pdftotext not found: PDFs are read without it, but more pages will ask you to compare them, and the laws of Indiana, Iowa and Maryland and some acts of Connecticut need it", "sudo apt install poppler-utils, brew install poppler, or winget install oschwartz10612.Poppler"


def _browser() -> Finding:
    what, install = "agent-browser (for JS-heavy pages)", "npm install -g agent-browser, then agent-browser install"
    if not shutil.which("agent-browser"):
        return "Agent integration", "OPTIONAL", f"{what}: not installed", install
    session = ["agent-browser", "--session", f"fazan-doctor-{os.getpid()}"]
    try:
        run = subprocess.run([*session, "open", "about:blank"], stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        subprocess.run([*session, "close"], stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        run = None
    if run is None or run.returncode:
        return "Agent integration", "OPTIONAL", f"{what}: installed, but cannot launch a browser", "agent-browser install"
    return "Agent integration", "OK", what, ""


def _has_plugin() -> bool:
    """Whether Claude Code has the skills from its plugin. Any doubt means no: the advice is then the usual one."""
    if not shutil.which("claude"):
        return False
    try:
        run = subprocess.run(["claude", "plugin", "list", "--json"], stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        return any(p["id"].startswith("fazan@") and p["enabled"] for p in json.loads(run.stdout))
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError, AttributeError):
        return False


def _instructions(plugin: bool = False) -> Iterator[Finding]:
    if plugin:
        yield "Agent integration", "OK", "agent skills from the Claude plugin", ""
    for place in _places():
        if plugin and not any((place / s.name).is_symlink() or (place / s.name).exists() for s in _skills()):
            continue  # `fazan setup` would give Claude every skill twice
        lost = [s.name for s in _skills() if (place / s.name).resolve() != s.resolve()
                and not (_is_skill_copy(place / s.name) and _skill_hash(place / s.name) == _skill_hash(s))]
        yield ("Agent integration", "OPTIONAL", f"agent skills in {place}: {', '.join(lost)} missing or outdated", "fazan setup") if lost else ("Agent integration", "OK", f"agent skills in {place}", "")


def _keys() -> Iterator[Finding]:
    """Which optional keys are set, never what their values are."""
    wanted = [(o.register, o.keys, o.get_key) for o in trademark.OFFICES.values() if o.keys]
    wanted.append(("Wayback Machine Save Page Now", ARCHIVE_KEYS, "Free Internet Archive account: https://archive.org/account/s3.php"))
    wanted.append(("Search of US federal courts (GovInfo)", (us_lower.KEY,), us_lower.GET_KEY))
    wanted.append(("Laws of Chile (Ley Chile)", (cl.KEY,), cl.GET_KEY))
    wanted.append(("Laws of France (Légifrance) and its ordinary courts (JUDILIBRE), both on PISTE", fr.KEYS, f"{fr.GET_KEY}. For the courts do the same with JUDILIBRE"))
    wanted.append(("Laws of New York (Open Legislation)", (us_states_ny.KEY,), us_states_ny.GET_KEY))
    wanted.append(("More US labour statistics a day (BLS)", (stats_national.BLS_KEY,), f"Free (raises the daily limit from 25 to 500 requests): {stats_national.BLS_GET_KEY}"))
    wanted.append(("Figures of the US Census Bureau", (stats_census.KEY,), stats_census.GET_KEY))
    wanted.append(("US national accounts (BEA)", (stats_bea.KEY,), stats_bea.GET_KEY))
    wanted.append(("US series and their past versions (FRED), shown and never saved", (stats_fred.KEY,), stats_fred.GET_KEY))
    for use, names, how in wanted:
        unset = [n for n in names if not os.environ.get(n, "").strip()]
        half = f", but {' and '.join(n for n in names if n not in unset)} is" if len(unset) < len(names) else ""
        yield (KEYS, "OPTIONAL", f"{use}: {' and '.join(unset)} not set{half}", how) if unset else (KEYS, "OK", f"{use}: {' and '.join(names)} set", "")


def cmd_doctor(a: argparse.Namespace) -> None:
    with ThreadPoolExecutor() as pool:
        browser, plugin = pool.submit(_browser), pool.submit(_has_plugin)
        sites = list(pool.map(_site, SITES))
        found = [_cache(), _pdf(), *sites, *_instructions(plugin.result()), browser.result(), *_keys()]
    missing = sum(state == "MISSING" for _, state, *_ in found)
    if getattr(a, "json", False):
        print(json.dumps({
            "version": version("fazan"),
            "python": platform.python_version(),
            "os": platform.system(),
            "ok": missing == 0,
            "missing": missing,
            "checks": [{"group": g, "status": s, "detail": w, **({"fix": h} if h else {})} for g, s, w, h in found],
        }, ensure_ascii=False, indent=2))
        raise SystemExit(EXIT_BLOCKED if missing else EXIT_OK)
    print(f"fazan {version('fazan')} (Python {platform.python_version()}, {platform.system()})")
    current, shown_fixes = None, set()
    # Nobody needs a key for the law of a case, so the ways to get fifteen of them are shown to those who ask. Half a pair is a mistake: always told.
    unset = [] if getattr(a, "keys", False) else [f for f in found if f[2].endswith(" not set")]
    if unset:
        named = "; ".join(what.partition(": ")[0] for _, _, what, _ in unset)
        found = [*(f for f in found if f not in unset), (KEYS, "OPTIONAL", f"{len(unset)} sources need a free key of your own, and have none: {named}", "nothing to do, unless you need one of them: `fazan doctor --keys` tells how to get it")]
    for group, state, what, how in found:
        if group != current:
            print(f"\n{group}")
            current = group
        print(f"  {state:<9}{what}")
        if how and (group, how) not in shown_fixes:
            print(f"           -> {how}")
            if group == "Official sources":
                shown_fixes.add((group, how))  # avoid repeating the same network hint for every unreachable site
    summary = f"{missing} required check(s) failed." if missing else "Ready: all required checks passed."
    print(f"\n{summary} An agent sandbox can be stricter than your terminal; run `fazan doctor` inside your agent too.")
    raise SystemExit(EXIT_BLOCKED if missing else EXIT_OK)
