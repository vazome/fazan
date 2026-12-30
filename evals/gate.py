"""Are the documents that the questions need there today? Asks each official site once, at Fazan's own pace, and starts no model.

    python evals/gate.py OUT [--small]     every needed document, and whether the deciding words are still in it
    python evals/gate.py OUT --sites       one small document for each site: for a check a few times a day
    python evals/gate.py OUT --history     how often each site answered in the looks noted in OUT/gate.jsonl

run_models.py does the first before and after a run. OUT is hidden from the tested agents, and nothing is put into a cache that one
of the two sides can use.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evals import score, score_discovery  # noqa: E402
from fazan import quotes  # noqa: E402

LONG = 150  # seconds for one document: a site that needs longer is no use to an agent either


def host_of(command: tuple[str, ...]) -> str:
    """The site a command of the answer key asks."""
    words = " ".join(command)
    for start, host in (("law boe", "www.boe.es"), ("law eu", "publications.europa.eu"), ("law es tc", "hj.tribunalconstitucional.es"), ("law es aepd", "www.aepd.es"),
                        ("law un", "docs.un.org"), ("law courts text ie", "judgments.courts.ie"), ("coi ecoi", "www.ecoi.net")):
        if words.startswith(start):
            return host
    if words.startswith("law hudoc"):
        return f"hudoc.{command[command.index('--site') + 1] if '--site' in command else 'echr'}.coe.int"
    return re.search(r"https?://([^/\s]+)", words)[1]


def needed(test: str, numbers: set[int]) -> dict[int, list[tuple[tuple[str, ...], str]]]:
    """question -> (command, deciding words) of one text for each act that decides it."""
    key = (score if test == "dated" else score_discovery).KEY
    return {k["q"]: [(tuple(r["texts"][0]), r["must_say"]) for r in k.get("rules", [k])] for k in key if k["q"] in numbers}


def look(commands: dict[tuple[str, ...], list[str]], out: Path) -> dict[tuple[str, ...], str]:
    """command -> why its document cannot be used now, or nothing. Every site is asked by one process at a time, with an empty cache."""
    by_host = defaultdict(list)
    for command in commands:
        by_host[host_of(command)].append(command)
    out.mkdir(parents=True, exist_ok=True)

    def ask(host: str) -> list[dict]:
        rows = []
        for command in by_host[host]:
            with tempfile.TemporaryDirectory(dir=out) as folder:
                locks = Path.home() / ".cache/fazan/locks"  # the pace is shared with every other run of Fazan
                locks.mkdir(parents=True, exist_ok=True)
                (Path(folder) / "fazan").mkdir()
                (Path(folder) / "fazan/locks").symlink_to(locks)
                start, why = time.time(), ""
                try:
                    run = subprocess.run([sys.executable, "-m", f"fazan.{command[0]}", *command[1:], "--out", f"{folder}/text"], cwd=ROOT, env=os.environ | {"XDG_CACHE_HOME": folder}, capture_output=True, text=True, timeout=LONG)
                    if run.returncode:
                        why = f"{'no answer' if run.returncode == 4 else 'not found'}: {(run.stderr.strip().splitlines() or ['?'])[-1][:200]}"
                    else:
                        text = quotes.flat(score.saved_words(Path(folder, "text")))
                        why = "; ".join(f"the deciding words are gone: {w[:60]}" for w in commands[command] if not re.search(w, text, re.I))
                except subprocess.TimeoutExpired:
                    why = f"no answer: more than {LONG} s"
            rows.append({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "host": host, "command": " ".join(command), "sec": round(time.time() - start, 1), "why": why})
        return rows

    with ThreadPoolExecutor(4) as pool:
        rows = [r for found in pool.map(ask, by_host) for r in found]
    with open(out / "gate.jsonl", "a", encoding="utf-8") as log:
        log.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    said = {r["command"]: r["why"] for r in rows}
    return {c: said[" ".join(c)] for c in commands}


def closed(asked: dict[str, tuple[str, set[int]]], out: Path) -> dict[str, list[str]]:
    """batch -> why it cannot be run now. `asked` is batch -> (test, numbers of its questions)."""
    texts = {b: needed(test, numbers) for b, (test, numbers) in asked.items()}
    commands: dict[tuple[str, ...], list[str]] = defaultdict(list)
    for questions in texts.values():
        for wanted in questions.values():
            for command, words in wanted:
                commands[command].append(words)
    said = look(commands, out)
    found = {b: [f"question {q}, {host_of(c)}: {said[c]}" for q, wanted in questions.items() for c, _ in wanted if said[c]] for b, questions in texts.items()}
    return {b: why for b, why in found.items() if why}


def history(log: Path) -> None:
    rows = [json.loads(ln) for ln in log.read_text(encoding="utf-8").splitlines()]
    for host in sorted({r["host"] for r in rows}):
        mine = [r for r in rows if r["host"] == host]
        bad = [r for r in mine if r["why"].startswith("no answer")]
        print(f"{host:<30} answered {len(mine) - len(bad)} of {len(mine)}, on {len({r['at'][:10] for r in mine})} days, slowest {max(r['sec'] for r in mine):.0f} s" + (f", last failure {bad[-1]['at']}" if bad else ""))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=lambda p: Path(p).resolve())
    ap.add_argument("--small", action="store_true")
    ap.add_argument("--sites", action="store_true")
    ap.add_argument("--history", action="store_true")
    ap.add_argument("--only", default="", help="a regular expression for the names of the sites, e.g. hudoc")
    o = ap.parse_args()
    if o.history:
        return history(o.out / "gate.jsonl")
    chosen = json.loads((ROOT / "evals/small_set.json").read_text(encoding="utf-8"))
    commands: dict[tuple[str, ...], list[str]] = defaultdict(list)
    for test, module in (("dated", score), ("find", score_discovery)):
        for wanted in needed(test, set(chosen[test]["questions"]) if o.small else {k["q"] for k in module.KEY}).values():
            for command, words in wanted:
                commands[command].append(words)
    commands = {c: w for c, w in commands.items() if re.search(o.only, host_of(c))}
    if o.sites:  # one article is lighter than a whole act
        light = sorted(commands, key=lambda c: "--article" not in c)
        commands = {c: commands[c] for c in {host_of(c): c for c in reversed(light)}.values()}
    said = look(commands, o.out)
    for command, why in said.items():
        print(f"{'ok ' if not why else 'BAD'} {host_of(command):<30} {' '.join(command)}{': ' + why if why else ''}")
    sys.exit(any(said.values()))


if __name__ == "__main__":
    main()
