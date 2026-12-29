"""Run both question sets on one model, with and without Fazan: `python evals/run_models.py OUT opus|sonnet|haiku|sol|astra|luna|neon ...`.

Each batch of four questions is a fresh headless agent in its own folder. The agents keep the user's own rules, hooks,
settings, permission checks and session logs, the same on both sides. A bubblewrap sandbox hides the answer keys (this
repository and earlier notes about it), and hides Fazan from the runs without it.
Runs already finished in OUT are kept. Needs bwrap, a login for each agent, and ANTIGRAVITY (its command) for neon.

`uv run --frozen python evals/run_models.py OUT collect` then puts the answers of every finished side, their scores and
totals in evals/results/, where design/benchmarks.py reads them.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent.parent
HOME = Path.home()
KIT = HOME / ".cache" / "fazan-kit"  # the version under test: made by kit(), outside every hidden folder
SKILLS = ("fazan-legal-research", "fazan-legal-sources", "fazan-web-archives")
EFFORT = "medium"
CODEX = {"sol": "gpt-6.2-sol", "astra": "gpt-6.3-astra", "luna": "gpt-6-luna"}
# US dollars per million tokens, list price on 26 December 2026: fresh input, cached input, output. Claude reports its own cost.
PRICES = {"sol": (2, .10, 10), "astra": (8, .40, 40), "luna": (.10, .01, .50), "neon": (3, .15, 15)}
# For this session only: the network in its shell sandbox, as the other two have, and the fazan command, as Claude has.
NEON = json.dumps({"permissions": {"allow": ["read_url(*)", "command(fazan)"]}})
READING = ["Read", "Write", "Edit", "Glob", "Grep", "WebSearch", "WebFetch", "Skill"]


def kit() -> None:
    shutil.rmtree(KIT, ignore_errors=True)
    KIT.mkdir(parents=True)
    shutil.copytree(ROOT / ".agents/skills", KIT / "skills")
    subprocess.run(["uv", "venv", "-q", KIT / "venv"], check=True)
    subprocess.run(["uv", "pip", "install", "-q", "--python", KIT / "venv/bin/python", ROOT], check=True)
    (KIT / "bin").mkdir()
    (KIT / "bin/fazan").symlink_to(KIT / "venv/bin/fazan")


def batches() -> list[tuple[str, str]]:
    out = []
    for name, file, extra in (("dated", "dated_law.md", ""), ("find", "discovery_cases.md", " No document identifiers are given in the questions. Find the primary official document, extract the exact facts from it, and quote a decisive verbatim sentence from it.")):
        head, rest = re.split(r"\n(?=1\. )", (ROOT / "evals" / file).read_text(encoding="utf-8"), maxsplit=1)
        body, tail = rest.split("\nWrite `answers.json`", 1)
        tail = tail.replace("in your output folder", "in the current folder").replace("a JSON list of 12 objects", "a JSON list of objects, one per question")
        questions = re.split(r"\n(?=\d+\. )", body.strip())
        for i in range(0, len(questions), 4):
            out.append((f"{name}-{i // 4 + 1}", f"Answer these questions from official sources. {re.search(r'Today is [^.]+[.]', head)[0]}{extra}\n\n" + "\n".join(questions[i:i + 4]) + "\n\nWrite `answers.json`" + tail))
    return out


def sandbox(work: Path, fazan: bool) -> list[str]:
    """Hide the answers on both sides, and Fazan on one. Nothing else of the user's setup is touched.

    Old logs of the agents and temporary folders can hold answers too. What was downloaded before the test is hidden, so Fazan starts
    with an empty cache on each side; only its record of when each site was last asked is shared.
    """
    answers = [ROOT.parent, HOME / "github/fazan", HOME / ".cache/fazan-evals", work.parents[2], *(p for d in (".claude", ".claude_personal") for p in (HOME / d / "projects").glob("*fazan*")), HOME / ".cache/fazan", HOME / ".cache/uv/git-v2", Path("/var/tmp"), Path("/tmp"),
               HOME / ".t3/worktrees", HOME / ".t3/userdata", HOME / ".codex/archived_sessions", HOME / ".codex/memories_v2", *(HOME / ".gemini/antigravity-cli" / d for d in ("brain", "conversations"))]
    tool = [KIT, HOME / ".local/share/uv/tools/fazan", *(HOME / ".agents/skills" / s for s in SKILLS)]
    cmd = ["bwrap", "--die-with-parent", "--bind", "/", "/", "--dev-bind", "/dev", "/dev", "--proc", "/proc"]
    for path in answers + ([] if fazan else [p.resolve() for p in tool]):
        if path.is_dir():
            cmd += ["--tmpfs", str(path)]
    if fazan:
        for skill in SKILLS:
            cmd += ["--ro-bind", str(KIT / "skills" / skill), str((HOME / ".agents/skills" / skill).resolve())]
        cache = work.parents[1] / "cache"
        cache.mkdir(exist_ok=True)
        (HOME / ".cache/fazan/locks").mkdir(parents=True, exist_ok=True)
        cmd += ["--bind", str(cache), str(HOME / ".cache/fazan"), "--bind", str(HOME / ".cache/fazan/locks"), str(HOME / ".cache/fazan/locks")]
    sessions = work.parent / "sessions"  # Codex writes its own log here, and helpers() reads it
    sessions.mkdir(exist_ok=True)
    return cmd + ["--bind", str(sessions), str(HOME / ".codex/sessions"), "--bind", str(work), str(work), "--chdir", str(work)]


def agent(model: str, prompt: str) -> list[str]:
    if model in ("opus", "sonnet", "haiku"):
        return ["claude", "-p", prompt, "--model", model, "--effort", EFFORT, "--permission-mode", "auto", "--output-format", "stream-json", "--verbose", "--allowedTools", *READING, "Bash(fazan:*)"]
    if model in CODEX:
        return ["codex", "exec", "-m", CODEX[model], "--effort", EFFORT, "--skip-git-repo-check", "--json", "--web-search", "live", "-s", "workspace-write", "-c", "sandbox_workspace_write.network_access=true", "--add-dir", str(HOME / ".cache/fazan"), prompt]
    return [*os.environ["ANTIGRAVITY"].split(), "--no-server", "--model", "gemini-4-neon", "--effort", EFFORT, "--mode", "auto", "--settings", NEON, "--output-format", "stream-json", "-p", prompt]


def helpers(rows: list[dict], sessions: Path = HOME / ".codex/sessions") -> list[dict]:
    """Tokens of the helper agents a Codex run started: its own log leaves them out, Claude's total has them in."""
    family, found = {r["thread_id"] for r in rows if r.get("type") == "thread.started"}, []
    for file in sorted(sessions.rglob("rollout-*.jsonl")):  # by time: a helper comes after the run that started it
        with file.open(encoding="utf-8", errors="replace") as log:
            first = log.readline()
        head = json.loads(first)["payload"] if first else {}
        source = head.get("source")
        spawn = (source.get("subagent") or {}) if isinstance(source, dict) else {}
        if isinstance(spawn, dict) and (spawn.get("thread_spawn") or {}).get("parent_thread_id") in family:
            family.add(head["id"])
            totals = [json.loads(ln)["payload"]["info"]["total_token_usage"] for ln in file.read_text(encoding="utf-8", errors="replace").splitlines() if '"total_token_usage"' in ln]
            found += totals[-1:]
    return found


def usage(model: str, log: Path) -> dict:
    """Output tokens, all tokens read, dollars at list price and turns, from the agent's own log."""
    rows = [json.loads(ln) for ln in log.read_text(encoding="utf-8").splitlines() if ln.startswith("{")]
    if model in ("opus", "sonnet", "haiku"):
        last = next(r for r in reversed(rows) if r.get("type") == "result")
        used = last["modelUsage"].values()
        return {"ok": not last.get("is_error"), "out": sum(u["outputTokens"] for u in used), "read": sum(u["inputTokens"] + u["cacheReadInputTokens"] + u["cacheCreationInputTokens"] for u in used), "usd": last["total_cost_usd"], "turns": last["num_turns"], "models": sorted(last["modelUsage"])}
    if model in CODEX:
        ends = [r["usage"] for r in rows if r.get("type") == "turn.completed"]
        extra = helpers(rows, log.parent / "sessions") if ends else []
        read, cached, out = (sum(u[k] for u in ends + extra) for k in ("input_tokens", "cached_input_tokens", "output_tokens"))
        turns = sum(r.get("type") == "item.completed" for r in rows)
    else:
        last = next(r["result"] for r in reversed(rows) if r.get("event") == "result")
        used, cached = last["usage"], last["usage"]["cache_read_tokens"]
        read, out = used["input_tokens"] + cached, used["output_tokens"]  # its input leaves the cached part out; its output has the thinking in
        ends = last["status"] == "SUCCESS"
        turns = sum("usage" in r.get("step_update", {}) for r in rows)
    fresh, hit, made = PRICES[model]
    return {"ok": bool(ends), "out": out, "read": read, "usd": ((read - cached) * fresh + cached * hit + out * made) / 1e6, "turns": turns}


def run(out: Path, model: str, fazan: bool, name: str, prompt: str) -> None:
    folder = out / f"{'with' if fazan else 'without'}-{model}" / name
    if (folder / "result.json").exists():
        return
    shutil.rmtree(folder, ignore_errors=True)
    work = folder / "work"
    work.mkdir(parents=True)
    if fazan:
        prompt += "\n\nUse fazan and its skills for the research. No case folder or answer.md is needed: only answers.json."
    env = {k: os.environ[k] for k in ("HOME", "USER", "CLAUDE_CONFIG_DIR") if k in os.environ} | {"PATH": f"{KIT / 'bin'}:{os.environ['PATH']}", "LANG": "C.UTF-8", "TERM": "dumb"}
    start = time.time()
    with open(folder / "log.jsonl", "w") as log, open(folder / "err.txt", "w") as err:
        try:
            code = subprocess.run(sandbox(work, fazan) + agent(model, prompt), env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=err, timeout=1500).returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
    try:
        row = {"code": code, "sec": round(time.time() - start), **usage(model, folder / "log.jsonl")}
    except (StopIteration, KeyError, IndexError) as error:
        row = {"code": code, "ok": False, "error": repr(error)}
    row["answered"] = (work / "answers.json").exists()
    if row["ok"]:
        (folder / "result.json").write_text(json.dumps(row))
    print(folder.parent.name, name, json.dumps(row), flush=True)


def answers_of(folder: Path, prompt: str) -> list[dict]:
    """The answers of one session. One that counted its questions from 1 again, as the example in the prompt does, gets their real numbers."""
    file = folder / "work/answers.json"
    found = json.loads(file.read_text(encoding="utf-8")) if file.exists() else []
    asked = [int(n) for n in re.findall(r"^(\d+)\. ", prompt, re.M)]
    if asked[0] != 1 and [a.get("q") for a in found] == list(range(1, len(asked) + 1)):
        print(f"{folder.parent.name} {folder.name}: numbered from 1, read as {asked[0]} to {asked[-1]}")
        found = [{**a, "q": q} for a, q in zip(found, asked)]
    return found


def collect(out: Path) -> None:
    sys.path.insert(0, str(ROOT))
    from evals import score, score_discovery

    results, scores = ROOT / "evals/results", {}
    results.mkdir(exist_ok=True)
    for test, scorer, commands in (("dated", score, [c for k in score.KEY for r in k["rules"] for c in r["texts"]]), ("find", score_discovery, [c for k in score_discovery.KEY for c in k["texts"]])):
        prompts = {n: p for n, p in batches() if n.startswith(test)}
        names = list(prompts)
        commands = sorted({tuple(c) for c in commands})
        with ThreadPoolExecutor(4) as pool:
            texts = dict(zip(commands, pool.map(scorer.official_text, commands)))
        for side in sorted(p for p in out.iterdir() if all((p / n / "result.json").exists() for n in names)):
            runs = [json.loads((side / n / "result.json").read_text()) for n in names]
            answers = [a for n in names for a in answers_of(side / n, prompts[n])]
            (results / f"{test}-{side.name}.json").write_text(json.dumps(answers, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            by_q = {a["q"]: a for a in answers}
            rows = [scorer.score(k, by_q.get(k["q"], {}), texts) for k in scorer.KEY]
            scores.setdefault(side.name, {})[test] = {
                "checks": {r["q"]: [r["fields"], r.get("rule_act", r.get("doc_id")), r.get("sentence", r.get("quote"))] for r in rows},
                "totals": {k: round(sum(r[k] for r in runs), 4) for k in ("sec", "out", "read", "usd", "turns")}}
            missed = [r["q"] for r in rows if not all(scores[side.name][test]["checks"][r["q"]])]
            print(test, side.name, f"{len(rows) - len(missed)}/{len(rows)}, missed {missed}")
    (results / "scores.json").write_text("{\n" + ",\n".join(f' "{side}": {json.dumps(tests)}' for side, tests in sorted(scores.items())) + "\n}\n")


if __name__ == "__main__":
    out, models = Path(sys.argv[1]).resolve(), sys.argv[2:]
    if models == ["collect"]:
        sys.exit(collect(out))
    if not os.getenv("KEEP_KIT"):  # set it for a second run beside a first one
        kit()
    only = os.getenv("ONLY", "")  # a regular expression for the names of the batches, e.g. dated
    limits = {who: threading.Semaphore(int(os.getenv("JOBS", "3"))) for who in ("claude", "codex", "neon")}  # for each login

    def one(job: tuple[Path, str, bool, str, str]) -> None:
        with limits["codex" if job[1] in CODEX else "neon" if job[1] == "neon" else "claude"]:
            run(*job)

    jobs = [(out, m, f, n, p) for n, p in batches() if re.match(only, n) for m in models for f in (True, False)]
    with ThreadPoolExecutor(len(jobs) or 1) as pool:
        list(pool.map(one, jobs))
