"""Run the question sets on a model with and without Fazan, as cheaply as is still honest. See evals/README.md.

    python evals/run_models.py OUT neon                 the plan and its estimated cost; starts nothing
    python evals/run_models.py OUT neon --go            runs what is missing, one session at a time for each login
    python evals/run_models.py OUT luna --small --go    eight questions that told sides apart before
    python evals/run_models.py OUT collect [--small]    scores the finished sides (reads official sites, calls no model)

Each batch of up to four questions is a fresh headless agent in its own folder. A bubblewrap sandbox hides the answer keys (this
repository and earlier notes about it), Fazan from the runs without it, and on both sides the user's own instructions, skills,
plugins and hooks. No settings file is changed. Needs bwrap, a login for each agent, and ANTIGRAVITY (its command) for neon.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import random
import re
import shutil
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evals import gate, official, paired  # noqa: E402
from fazan import doctor  # noqa: E402
from evals.agent_logs import CLAUDE, CODEX, HOME, limit, login, no_answers, used  # noqa: E402

KIT = HOME / ".cache" / f"fazan-kit{os.getenv('FAZAN_EVAL_KIT', '')}"  # the version under test: made by kit(), outside every hidden folder. Two versions at a time need two names
SKILLS = ("fazan", "fazan-legal-research", "fazan-legal-sources", "fazan-web-archives")
EFFORT = "medium"
SETUP = "lean-1"  # raise it when the sandbox or what it hides changes: sessions of another setup are never reused or scored together
RESULTS = ROOT / "evals/results"
QUESTIONS = Path(os.getenv("FAZAN_EVAL_QUESTIONS") or ROOT / "evals").resolve()  # another folder with the same four files: a sealed set
# This repository is public, with the answer key in it. A sandbox cannot shut one page of a site, so these names lead nowhere, on both sides.
SHUT = ("github.com", "www.github.com", "api.github.com", "raw.githubusercontent.com", "codeload.github.com", "gist.github.com", "objects.githubusercontent.com", "github.io", "vazome.github.io",
        "pypi.org", "www.pypi.org", "files.pythonhosted.org", "cdn.jsdelivr.net", "deepwiki.com", "sourcegraph.com")
# A search or reading tool of the provider does not pass the sandbox. A session whose log names one of these had the key in reach.
KEY_NAMES = re.compile(r"vazome/fazan|vazome%2Ffazan|vazome\.github\.io|pypi\.org/\w+/fazan|dated_law\.(?:json|md)|discovery_cases\.(?:json|md)", re.I)
TIMES = 4  # a session may use this many times the mean of its model: one of 88 sessions of 29 December 2026 did
# For this session only: the network in its shell sandbox, as the other two have, and the fazan command, as Claude has.
NEON = json.dumps({"permissions": {"allow": ["read_url(*)", "command(fazan)"]}})
READING = ["Read", "Write", "Edit", "Glob", "Grep", "WebSearch", "WebFetch", "Skill"]


def kit() -> None:
    shutil.rmtree(KIT, ignore_errors=True)
    KIT.mkdir(parents=True)
    shutil.copytree(ROOT / ".agents/skills", KIT / "skills")
    for name, text in doctor.helper_files().items():
        (KIT / name).parent.mkdir(parents=True, exist_ok=True)
        (KIT / name).write_text(text, encoding="utf-8")
    subprocess.run(["uv", "venv", "-q", KIT / "venv"], check=True)
    subprocess.run(["uv", "pip", "install", "-q", "--python", KIT / "venv/bin/python", ROOT], check=True)
    (KIT / "bin").mkdir()
    (KIT / "bin/fazan").symlink_to(KIT / "venv/bin/fazan")
    for file in [*(KIT / "skills").rglob("*.md"), *(KIT / "venv").glob("lib/*/site-packages/fazan/**/*.md"), *(KIT / "venv").glob("lib/*/site-packages/fazan*.dist-info/METADATA")]:
        file.write_text(re.sub(r"(?:https?://)?(?:raw\.githubusercontent\.com|github\.com)/vazome/fazan[\w./#-]*", "the project page", file.read_text(encoding="utf-8")), encoding="utf-8")  # else our own text would lead there


def batches(small: bool = False, shuffle: int | None = None) -> list[tuple[str, str]]:
    """(name, prompt) of every session of one side: all questions, or the small fixed set."""
    chosen = json.loads((ROOT / "evals/small_set.json").read_text(encoding="utf-8")) if small else {}
    out = []
    for name, file, extra in (("dated", "dated_law.md", ""), ("find", "discovery_cases.md", " No document identifiers are given in the questions. Find the primary official document, extract the exact facts from it, and quote a decisive verbatim sentence from it.")):
        head, rest = re.split(r"\n(?=1\. )", (QUESTIONS / file).read_text(encoding="utf-8"), maxsplit=1)
        body, tail = rest.split("\nWrite `answers.json`", 1)
        tail = tail.replace("in your output folder", "in the current folder").replace("a JSON list of 12 objects", "a JSON list of objects, one per question")
        questions = re.split(r"\n(?=\d+\. )", body.strip())
        if small:
            questions = [q for q in questions if int(q.split(".")[0]) in chosen[name]["questions"]]
        if shuffle is not None:
            random.Random(shuffle).shuffle(questions)
        today = re.search(r"Today is ([^.]+)[.]", head)[1]
        day = f"For these questions today is {today}, also where your computer or your instructions show another date."
        for i in range(0, len(questions), 4):
            out.append((f"{'small-' if small else ''}{name}-{i // 4 + 1}", f"Answer these questions from official sources. {day}{extra}\n\n" + "\n".join(questions[i:i + 4]) + "\n\nWrite `answers.json`" + tail))
    return out


def personal() -> list[Path]:
    """What the user added for their own work: it costs tokens in every request, and a hook of theirs may shorten what a command prints."""
    claude = Path(os.getenv("CLAUDE_CONFIG_DIR") or HOME / ".claude")
    names = [*(claude / n for n in ("CLAUDE.md", "RTK.md", "settings.json", "settings.local.json", "plugins", "agents", "commands", "rules", "skills")),
             *(HOME / ".codex" / n for n in ("AGENTS.md", "hooks.json", "plugins", "agents")), HOME / ".agents/skills",
             *(HOME / ".gemini" / n for n in ("AGENTS.md", "GEMINI.md", "config/plugins", "config/skills", "config/config.json", "config/mcp_config.json"))]
    return [p.resolve() for p in names if p.exists()]


def sandbox(work: Path, fazan: bool) -> list[str]:
    """Hide the answers and the user's own setup on both sides, and Fazan on one.

    Old logs of the agents and temporary folders can hold answers too. What was downloaded before the test is hidden, so Fazan starts
    with an empty cache on each side; only its record of when each site was last asked is shared.
    """
    side, out = work.parents[2], work.parents[3]
    answers = [ROOT.parent, QUESTIONS, HOME / "github/fazan", HOME / ".cache/fazan-evals", official.KEPT, out, *(p for d in (".claude", ".claude_personal") for p in (HOME / d / "projects").glob("*fazan*")), HOME / ".cache/fazan", HOME / ".cache/uv/git-v2", Path("/var/tmp"), Path("/tmp"),
               HOME / ".t3/worktrees", HOME / ".t3/userdata", HOME / ".codex/archived_sessions", HOME / ".codex/memories_v2", *(HOME / ".gemini/antigravity-cli" / d for d in ("brain", "conversations"))]
    tool = [*{KIT, *(HOME / ".cache").glob("fazan-kit*")}, HOME / ".local/share/uv/tools/fazan", *(HOME / ".agents/skills" / s for s in SKILLS)]
    (side / "empty.json").write_text("{}")
    (side / "hosts").write_text(Path("/etc/hosts").read_text() + "".join(f"0.0.0.0 {name}\n:: {name}\n" for name in SHUT))
    cmd_hosts = ["--ro-bind", str(side / "hosts"), str(Path("/etc/hosts").resolve())]
    (side / "empty.txt").write_text("")  # not /dev/null: a sandbox may not open a device, and the agent would see an error
    cmd = ["bwrap", "--die-with-parent", "--unshare-pid", "--bind", "/", "/", "--dev-bind", "/dev", "/dev", "--proc", "/proc", *cmd_hosts]  # its own processes: a stopped session leaves none behind
    for path in dict.fromkeys(answers + ([] if fazan else [p.resolve() for p in tool]) + personal()):
        if path.is_dir():
            cmd += ["--tmpfs", str(path)]
        elif path.exists():
            cmd += ["--ro-bind", str(side / ("empty.json" if path.suffix == ".json" else "empty.txt")), str(path)]
    if fazan:
        for home in dict.fromkeys(p for p in personal() if p.name == "skills" and ".gemini" not in p.parts):
            for skill in SKILLS:
                cmd += ["--ro-bind", str(KIT / "skills" / skill), str(home / skill)]
        for name in doctor.helper_files():  # into a folder that stands empty in the sandbox
            home = Path(os.getenv("CLAUDE_CONFIG_DIR") or HOME / ".claude") if name.startswith(".claude") else HOME / ".codex"
            if (KIT / name).exists():
                cmd += ["--ro-bind", str(KIT / name), str(home / "agents" / Path(name).name)]
        cache = side / "cache"
        cache.mkdir(exist_ok=True)
        (HOME / ".cache/fazan/locks").mkdir(parents=True, exist_ok=True)
        cmd += ["--bind", str(cache), str(HOME / ".cache/fazan"), "--bind", str(HOME / ".cache/fazan/locks"), str(HOME / ".cache/fazan/locks")]
    sessions = work.parent / "sessions"  # Codex writes its own log here, and agent_logs reads it
    sessions.mkdir(exist_ok=True)
    (HOME / ".codex/sessions").mkdir(parents=True, exist_ok=True)
    return cmd + ["--bind", str(sessions), str(HOME / ".codex/sessions"), "--bind", str(work), str(work), "--chdir", str(work)]


def agent(model: str, prompt: str) -> list[str]:
    if model in CLAUDE:
        return ["claude", "-p", prompt, "--model", CLAUDE[model], "--effort", EFFORT, "--permission-mode", "auto", "--output-format", "stream-json", "--verbose", "--strict-mcp-config", "--tools", ",".join([*READING, "Bash", "Task"]), "--allowedTools", *READING, "Bash(fazan:*)"]
    if model in CODEX:
        return ["codex", "exec", "-m", CODEX[model], "--effort", EFFORT, "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules", "--no-read-memories", "--json", "--web-search", "live", "-s", "workspace-write", "-c", "sandbox_workspace_write.network_access=true", "--add-dir", str(HOME / ".cache/fazan"), prompt]
    return [*os.environ.get("ANTIGRAVITY", "antigravity").split(), "--no-server", "--model", "gemini-4-neon", "--effort", EFFORT, "--mode", "auto", "--settings", NEON, "--output-format", "stream-json", "-p", prompt]


def numbers(prompt: str) -> set[int]:
    return {int(n) for n in re.findall(r"^(\d+)\. ", prompt, re.M)}


def test_of(batch: str) -> str:
    return batch.split("-")[-2]  # dated-1, small-dated-1


def shaken(folder: Path, batch: str, prompt: str) -> list[str]:
    """Why a session cannot count: a place with the answer key is in its log, or a site this batch needs left two or more calls without an answer.

    Fixed on 29 December 2026, before any run was scored with it: such a session is disturbed, and so is the other side of its pair,
    whatever they answered. Both are run again; after the second time the batch is reported as not measurable.
    """
    hosts = {gate.host_of(c) for wanted in gate.needed(test_of(batch), numbers(prompt)).values() for c, _ in wanted}
    leaks = {m[0].lower() for f in (folder / "log.jsonl", *(folder / "sessions").rglob("rollout-*.jsonl")) if f.exists() for m in KEY_NAMES.finditer(f.read_text(encoding="utf-8", errors="replace"))}
    return ([f"INVALID, the answer key was in reach: {', '.join(sorted(leaks))}"] if leaks else []) + [f"{host} gave no answer to {n} calls" for host, n in no_answers(folder, hosts).items() if n > 1]


def full_prompt(prompt: str, fazan: bool) -> str:
    return prompt + ("\n\nUse fazan and its skills for the research. No case folder or answer.md is needed: only answers.json." if fazan else "")


def fingerprint(model: str, prompt: str) -> str:
    """What a result depends on, except Fazan itself, the day and the version of the agent's program: those are written beside it."""
    return hashlib.sha256(json.dumps([SETUP, model, *(a.replace(str(HOME), "~") for a in agent(model, prompt)[1:])]).encode()).hexdigest()[:10]


def fazan_files() -> dict[str, str]:
    files = [p for d in ("fazan", ".agents/skills") for p in sorted((ROOT / d).rglob("*")) if p.is_file() and "__pycache__" not in p.parts]
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()[:10] for p in files}


def touched(old: dict[str, str], now: dict[str, str], log: str) -> list[str]:
    """The files of Fazan that changed since a session and that it can have used. In doubt a file counts as used."""
    def could(file: str) -> bool:
        stem = Path(file).stem
        if "/references/" in file:
            return f"{stem}.md" in log
        place = re.match(r"fazan/([a-z]{2})(_\w+)?\.py$", file)
        if place and place[1] not in ("es", "eu", "uk", "un"):  # the others are also reached by `compare` and `search` without their name
            return bool(re.search(rf"\b(?:law|--in) {place[1]}\b", log))
        return "fazan stats" in log if stem.startswith(("stats", "_stats")) else True
    return [f for f in sorted(old.keys() | now.keys()) if old.get(f) != now.get(f) and could(f)]


def attempts(out: Path, side: str, batch: str, key: str) -> list[Path]:
    """The folders of this batch that hold a result for the same model, settings and prompt, oldest first."""
    return sorted((p.parent for p in (out / side / batch).glob(f"{key}-*/result.json")), key=lambda p: int(p.name.rpartition("-")[2]))


def load(folder: Path) -> dict:
    """The result of a session."""
    return json.loads((folder / "result.json").read_text())


def usable(folders: list[Path]) -> Path | None:
    """The newest one that counts. A stopped session counts, or a side could try again until it is lucky; a failed login does not."""
    return next((f for f in reversed(folders) if load(f)["status"] != "failed"), None)


def past_mean(model: str) -> dict[tuple[str, str], tuple[float, float, int]]:
    """(side, test) -> (dollars, tokens read, number of sessions) of a mean session, from the newest saved round that has this model."""
    for file in (RESULTS / "lean/scores.json", RESULTS / "scores.json", *sorted(RESULTS.glob("20*/scores.json"), reverse=True)):
        saved = json.loads(file.read_text()) if file.exists() else {}
        found = {(s, t): (v["totals"]["usd"] / n, v["totals"]["read"] / n, n) for s in ("with", "without") for t, v in saved.get(f"{s}-{model}", {}).items() for n in [len(v.get("sessions", ())) or {"dated": 8, "find": 3}[t]]}
        if len(found) == 4:
            return found
    return {}


def version(model: str) -> str:
    try:
        return subprocess.run([*agent(model, "")[:1], "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def plan(out: Path, o: argparse.Namespace) -> list[dict]:
    """Every session asked for, what is reused and why, and what the rest will probably cost. Starts nothing."""
    now, jobs = fazan_files(), []
    for m in o.models:
        means, program = past_mean(m), version(m)
        whole = list(means.values())
        roof = tuple(TIMES * sum(x[i] * x[2] for x in whole) / sum(x[2] for x in whole) for i in (0, 1)) if whole else (None, None)
        cap = (o.session_usd or roof[0], o.session_tokens or roof[1])
        if None in cap:
            raise SystemExit(f"no earlier round of {m} to estimate from: give --session-usd and --session-tokens")
        for at, (name, text) in enumerate(batches(o.small, o.shuffle)):
            for side in ("with", "without") if o.first == "with" or o.first == "mixed" and at % 2 == 0 else ("without", "with"):
                if o.side not in (side, None) or not re.search(o.only, name):
                    continue
                prompt = full_prompt(text, side == "with")
                key = fingerprint(m, prompt)
                tries = {s: attempts(out, f"{s}-{m}", name, fingerprint(m, full_prompt(text, s == "with"))) for s in ("with", "without")}
                old, pair = usable(tries[side]), [load(f) for t in tries.values() if (f := usable(t))]
                bad = [why for r in pair for why in r["disturbed"]]
                twice = max(sum(bool(load(f)["disturbed"]) for f in t) for t in tries.values()) > 1
                why = "new" if old is None else "asked again" if o.again else f"disturbed: {bad[0]}" if bad and not twice else ""
                note = ""
                if old and not why:
                    r = load(old)
                    changed = touched(r["fazan"], now, (old / "log.jsonl").read_text(errors="replace")) if side == "with" else []
                    if changed:
                        why = f"Fazan changed: {', '.join(changed[:3])}{' ...' if len(changed) > 3 else ''}"
                    age = (datetime.now(timezone.utc) - datetime.fromisoformat(r["date"])).days
                    note = f"{r['status']}, {age} days old" + ("; NOT MEASURABLE, disturbed twice" if bad else "") + (f"; made with {r['program']}, now {program}" if r["program"] != program else "") + ("; an older Fazan, but no file it used has changed" if side == "with" and r["fazan"] != now and not changed else "")
                usd, read = means.get((side, test_of(name)), cap)[:2]
                jobs.append({"model": m, "side": side, "batch": name, "prompt": prompt, "key": key, "why": why, "usd": usd, "read": read, "cap": cap, "program": program})
                print(f"{side + '-' + m:<14} {name:<14} " + (f"RUN ({why}), about ${usd:.2f}, {usd and read / 1e6:.2f}M tokens" if why else f"reuse: {note}"))
    todo = [j for j in jobs if j["why"]]
    for who in dict.fromkeys(login(j["model"]) for j in jobs):
        mine = [j for j in todo if login(j["model"]) == who]
        usd, read = sum(j["usd"] for j in mine), sum(j["read"] for j in mine)
        share = limit(who, out)
        print(f"\n{who}: {len(mine)} sessions to run, {sum(login(j['model']) == who for j in jobs) - len(mine)} reused. Estimate ${usd:.2f} at list price without search fees, {read / 1e6:.1f}M tokens read, from earlier sessions.")
        print(f"  Limits: a session {', '.join(sorted({'${:.2f} or {:.1f}M tokens'.format(j['cap'][0], j['cap'][1] / 1e6) for j in mine})) or 'none'}, {o.minutes} minutes; this run ${o.run_usd or 1.5 * usd:.2f} and {(o.run_tokens or 1.5 * read) / 1e6:.1f}M tokens.")
        print(f"  5-hour limit: {f'{share[0]}% used ({share[1]}); no new session from {o.share}%' if share else 'not known now; for Claude and Codex the first session tells it'}")
    return jobs


def watch(process: subprocess.Popen, model: str, folder: Path, usd: float, read: float, minutes: float, every: float = 3) -> str:
    """Wait for the agent. What stopped it, or nothing."""
    start = time.time()
    while True:
        try:
            process.wait(every)
            return ""
        except subprocess.TimeoutExpired:
            now = used(model, folder)
            why = f"over ${usd:.2f}" if now["usd"] > usd else f"over {read / 1e6:.1f}M tokens" if now["read"] > read else f"over {minutes:g} minutes" if time.time() - start > 60 * minutes else ""
        if why and process.poll() is None:
            for sign in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(process.pid, sign)
                    process.wait(5)
                    break
                except subprocess.TimeoutExpired:
                    continue
            return why


def run(out: Path, job: dict, usd: float, read: float, minutes: float) -> dict:
    model, fazan = job["model"], job["side"] == "with"
    group = out / f"{job['side']}-{model}" / job["batch"]
    taken = [int(p.name.rpartition("-")[2]) for p in group.glob(f"{job['key']}-*")]
    folder = group / f"{job['key']}-{max(taken, default=0) + 1}"
    work = folder / "work"
    work.mkdir(parents=True)
    env = {k: os.environ[k] for k in ("HOME", "USER", "CLAUDE_CONFIG_DIR") if k in os.environ} | {"PATH": f"{KIT / 'bin'}:{os.environ['PATH']}", "LANG": "C.UTF-8", "TERM": "dumb"}
    start = time.time()
    with open(folder / "log.jsonl", "w") as log, open(folder / "err.txt", "w") as err:
        process = subprocess.Popen(sandbox(work, fazan) + agent(model, job["prompt"]), env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=err, start_new_session=True)
        try:
            why = watch(process, model, folder, usd, read, minutes)
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
    now = used(model, folder)
    row = {"status": "stopped" if why else "finished" if now["ok"] else "failed", "stopped": why, "code": process.returncode, "sec": round(time.time() - start), **now, "answered": (work / "answers.json").exists(),
           "date": datetime.now(timezone.utc).isoformat(timespec="seconds"), "setup": SETUP, "program": job["program"], "fazan": fazan_files() if fazan else {},
           "disturbed": shaken(folder, job["batch"], job["prompt"])}
    (folder / "result.json").write_text(json.dumps(row))
    job["done"] = folder
    print(f"{job['side']}-{model}", job["batch"], json.dumps({k: v for k, v in row.items() if k != "fazan"}), flush=True)
    return row


def go(out: Path, jobs: list[dict], o: argparse.Namespace) -> None:
    """The sessions of one login, `--jobs` at a time, until one of the limits is reached. The two sides of a batch follow each other.

    A session that has started keeps its whole own limit, or the last one of a run would be stopped for what others used. So a run
    can pass its limit by one session at most.
    """
    todo = [j for j in jobs if j["why"]]
    most = (o.run_usd or 1.5 * sum(j["usd"] for j in todo), o.run_tokens or 1.5 * sum(j["read"] for j in todo))
    spent, left, stop = [0.0, 0.0], len(todo), ""
    for i in range(0, len(todo), o.jobs):
        group = todo[i:i + o.jobs]
        share = limit(login(group[0]["model"]), out)
        if share and share[0] >= o.share:
            stop = f"{share[0]}% of the 5-hour limit is used"
        elif any(spent[k] + sum(j[what] for j in group) > most[k] for k, what in enumerate(("usd", "read"))):
            stop = f"${spent[0]:.2f} and {spent[1] / 1e6:.1f}M tokens of this run are used, and the next session needs more than is left"
        if stop:
            break
        if i and o.pause:
            time.sleep(o.pause)
        with ThreadPoolExecutor(len(group)) as pool:
            rows = list(pool.map(lambda j: run(out, j, *j["cap"], o.minutes), group))
        spent = [spent[0] + sum(r["usd"] for r in rows), spent[1] + sum(r["read"] for r in rows)]
        left -= len(group)
        if all(r["status"] == "failed" for r in rows):
            stop = "the last session failed: see its err.txt"
            break
    print(f"{login(todo[0]['model'])}: ${spent[0]:.2f}, {spent[1] / 1e6:.1f}M tokens. " + (f"STOPPED, {left} sessions not started: {stop}" if left else "All done."), flush=True)


def answers_of(folder: Path, prompt: str) -> list[dict]:
    """The answers of one session. One that counted its questions from 1 again, as the example in the prompt does, gets their real numbers."""
    file = folder / "work/answers.json"
    found = json.loads(file.read_text(encoding="utf-8")) if file.exists() else []
    asked = [int(n) for n in re.findall(r"^(\d+)\. ", prompt, re.M)]
    if asked != list(range(1, len(asked) + 1)) and [a.get("q") for a in found] == list(range(1, len(asked) + 1)):
        print(f"{folder}: numbered from 1, read as {asked}")
        found = [{**a, "q": q} for a, q in zip(found, asked)]
    return found


def collect(out: Path, small: bool, shuffle: int | None = None) -> None:
    """Scores of every side that has all its batches, with the present questions and settings. Old rounds stay where they are."""
    from evals import score, score_discovery

    if any(out.glob("with*/*/result.json")):  # one folder for each batch: made before SETUP
        raise SystemExit(f"{out} is an old round, made with another setup and other questions. Its scores are in {RESULTS}, and it is not scored again.")
    results, scores = RESULTS / "lean" / ("small" if small else ""), {}
    results.mkdir(parents=True, exist_ok=True)
    now = fazan_files()
    for test, scorer in (("dated", score), ("find", score_discovery)):
        prompts = {n: p for n, p in batches(small, shuffle) if test_of(n) == test}
        asked = {n for p in prompts.values() for n in numbers(p)}
        key = [k for k in scorer.KEY if k["q"] in asked]
        sides = {}
        for side in sorted(p.name for p in out.iterdir() if re.match(r"with(out)?-", p.name)):
            where, model = side.split("-")
            tries = {n: attempts(out, side, n, fingerprint(model, full_prompt(p, where == "with"))) for n, p in prompts.items()}
            missing = [n for n, t in tries.items() if usable(t) is None]
            if missing:
                print(test, side, f"not complete, missing: {', '.join(missing)}")
            else:
                sides[side] = tries
        if not sides:
            continue
        commands = sorted({tuple(c) for k in key for c in (k["texts"] if "texts" in k else [c for r in k["rules"] for c in r["texts"]])})
        with ThreadPoolExecutor(4) as pool:
            texts = dict(zip(commands, pool.map(scorer.official_text, commands)))

        def check(folder: Path, name: str) -> dict[int, list[bool]]:
            by_q = {a.get("q"): a for a in answers_of(folder, prompts[name])}
            mine = [k for k in key if re.search(rf"^{k['q']}\. ", prompts[name], re.M)]
            return {k["q"]: [r["fields"], r.get("rule_act", r.get("doc_id")), r.get("sentence", r.get("quote"))] for k in mine for r in [scorer.score(k, by_q.get(k["q"], {}), texts)]}

        for side, tries in sides.items():
            used_folders = {n: usable(t) for n, t in tries.items()}
            runs = {n: load(f) for n, f in used_folders.items()}
            other = side.replace("with-", "without-") if side.startswith("with-") else side.replace("without-", "with-")
            pair = {n: [f for f in (used_folders[n], usable(sides.get(other, {}).get(n, []))) if f] for n in prompts}
            bad = {n: why for n, both in pair.items() if (why := [w for f in both for w in load(f)["disturbed"]])}
            out_of = {q for n in bad for q in numbers(prompts[n])}
            checks = {q: c for n, f in used_folders.items() for q, c in check(f, n).items()}
            others = [load(f) for n, t in tries.items() for f in t if f != used_folders[n]]
            stopped = {n: r["stopped"] for n, r in runs.items() if r["status"] == "stopped"}
            dates = sorted(r["date"][:10] for r in runs.values())
            (results / f"{test}-{side}.json").write_text(json.dumps([a for n, f in used_folders.items() for a in answers_of(f, prompts[n])], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            scores.setdefault(side, {})[test] = {
                "setup": SETUP, "set": score_discovery.SET if test == "find" else "", "dates": [dates[0], dates[-1]], "programs": sorted({r["program"] for r in runs.values()}), "stopped": stopped, "disturbed": bad,
                "older_fazan": sum(r["fazan"] not in ({}, now) for r in runs.values()),
                "not_used": {"sessions": len(others), "usd": round(sum(r["usd"] for r in others), 4)},
                "checks": checks,
                "each": {n: {"questions": sorted(numbers(prompts[n])), "right": sum(all(checks[q]) for q in numbers(prompts[n])), **{k: r[k] for k in ("usd", "usd_searches", "read", "sec")}} for n, r in runs.items()},
                "totals": {k: round(sum(r[k] for r in runs.values()), 4) for k in ("sec", "out", "read", "usd", "usd_searches", "searches", "turns")},
                "sessions": [r["sec"] for r in runs.values()]}
            if bad:
                clean = [q for q in checks if q not in out_of]
                print(f"  DISTURBED on one of the two sides: {bad}. Without them {side} has {sum(all(checks[q]) for q in clean)}/{len(clean)}")
            missed, t = [q for q, c in checks.items() if not all(c)], scores[side][test]["totals"]
            print(f"{test} {side}: {len(key) - len(missed)}/{len(key)}, missed {missed}; ${t['usd']:.2f}, with list-price search fees ${t['usd_searches']:.2f} ({t['searches']} searches); sessions of {dates[0]} to {dates[-1]}"
                  + (f"; {scores[side][test]['older_fazan']} with an older Fazan" if scores[side][test]["older_fazan"] else "") + (f"; STOPPED, and scored with what was written: {stopped}" if stopped else "") + (f"; {len(others)} more sessions not used, ${sum(r['usd'] for r in others):.2f}" if others else ""))
            for n, t in tries.items():
                good = [f for f in t if load(f)["status"] == "finished"]
                if len(good) > 1:
                    again(n, side, *((check(f, n), load(f)) for f in good[-2:]))
        for side in [s for s in sides if s.startswith("with-") and s.replace("with-", "without-") in sides]:
            against(test, side, *(scores[s][test] for s in (side, side.replace("with-", "without-"))))
    if small:
        print("The small set is an alarm for something broken and no evidence: its questions were chosen because they had failed before.")
    if scores:
        (results / "scores.json").write_text("{\n" + ",\n".join(f' "{side}": {json.dumps(tests)}' for side, tests in sorted(scores.items())) + "\n}\n")


def against(test: str, side: str, mine: dict, plain: dict) -> None:
    """The two sides question by question and session by session. A batch disturbed on either side is left out on both."""
    keep = [n for n in mine["each"] if n not in mine["disturbed"]]
    if len(keep) < len(mine["each"]):
        print(f"{test} {side}: compared without the disturbed {', '.join(mine['disturbed'])}")
    if not keep:
        return
    asked = [q for n in keep for q in mine["each"][n]["questions"]]
    found = [paired.questions(*({q: all(s["checks"][q]) for q in asked} for s in (mine, plain)))]
    for what, name, unit in (("right", "right answers", "{:+.2f}"), ("usd", "dollars without search fees", "{:+.3f}"), ("usd_searches", "dollars with search fees", "{:+.3f}"), ("read", "tokens read", "{:+,.0f}"), ("sec", "seconds", "{:+.0f}")):
        found.append(paired.sessions(name, [mine["each"][n][what] - plain["each"][n][what] for n in keep], unit))
    mine["paired"] = [line for line, _ in found]
    print("\n".join(f"{test} {side}, {line}" for line in mine["paired"]))


def again(name: str, side: str, old: tuple[dict, dict], new: tuple[dict, dict]) -> None:
    """The same question asked twice: did the model or the sites change? Two or more of four questions, or half as many tokens more or less, says so."""
    flips = [q for q in new[0] if all(new[0][q]) != all(old[0][q])]
    ratio = new[1]["read"] / max(1, old[1]["read"])
    print(f"  asked again, {name} {side}: {old[1]['date'][:10]} -> {new[1]['date'][:10]}, other result in {flips or 'no question'}, tokens x{ratio:.2f}: " + ("DIFFERENT, run this side again in full" if len(flips) > 1 or not 1 / 1.5 < ratio < 1.5 else "no sign of a change"))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=lambda p: Path(p).resolve())
    ap.add_argument("models", nargs="+", choices=[*CLAUDE, *CODEX, "neon", "collect"], metavar="MODEL|collect")
    ap.add_argument("--go", action="store_true", help="start the sessions of the plan; without it nothing is started")
    ap.add_argument("--small", action="store_true", help="the eight questions of evals/small_set.json")
    ap.add_argument("--only", default="", help="a regular expression for the names of the batches, e.g. dated")
    ap.add_argument("--side", choices=["with", "without"])
    ap.add_argument("--first", choices=["with", "without", "mixed"], default="mixed", help="which side of a batch starts (default: they take turns)")
    ap.add_argument("--shuffle", type=int, metavar="SEED", help="put the questions into batches in another order; give collect the same number")
    ap.add_argument("--again", action="store_true", help="run also what could be reused: for a release, or to see whether the model changed")
    ap.add_argument("--session-usd", type=float, help=f"stop a session above this, at list price (default: {TIMES} times the mean session of the model)")
    ap.add_argument("--session-tokens", type=float, help="the same in tokens read")
    ap.add_argument("--run-usd", type=float, help="for each login: start no session that would pass this (default: 1.5 times the estimate)")
    ap.add_argument("--run-tokens", type=float, help="the same in tokens read")
    ap.add_argument("--share", type=float, default=50, help="start no session once this percent of the 5-hour limit is used (default: 50)")
    ap.add_argument("--minutes", type=float, default=25)
    ap.add_argument("--pause", type=float, default=0, help="seconds between two sessions of a login")
    ap.add_argument("--jobs", type=int, default=1, help="sessions at a time for each login")
    o = ap.parse_args()
    if "collect" in o.models:
        return collect(o.out, o.small, o.shuffle)
    jobs = plan(o.out, o)
    todo = [j for j in jobs if j["why"]]
    if not o.go:
        return print("\nNothing was started. Add --go to run this plan.")
    shut = gate.closed({j["batch"]: (test_of(j["batch"]), numbers(j["prompt"])) for j in todo}, o.out)
    for batch, why in shut.items():
        print(f"NOT STARTED on either side: {batch}, {'; '.join(why)}", flush=True)
    jobs = [j for j in jobs if j["batch"] not in shut]
    todo = [j for j in jobs if j["why"]]
    if any(j["side"] == "with" for j in todo):
        kit()
    logins = [[j for j in jobs if login(j["model"]) == who] for who in dict.fromkeys(login(j["model"]) for j in todo)]
    with ThreadPoolExecutor(len(logins) or 1) as pool:
        list(pool.map(lambda mine: go(o.out, mine, o), logins))
    ran = [j for j in todo if "done" in j]
    after = gate.closed({j["batch"]: (test_of(j["batch"]), numbers(j["prompt"])) for j in ran}, o.out) if ran else {}
    for j in ran:
        row = load(j["done"])
        row["disturbed"] += [f"after the run: {why}" for why in after.get(j["batch"], [])]
        (j["done"] / "result.json").write_text(json.dumps(row))
        if row["disturbed"]:
            print(f"DISTURBED, both sides will be run again: {j['batch']} {j['model']} ({j['side']}), {'; '.join(row['disturbed'])}")


if __name__ == "__main__":
    main()
