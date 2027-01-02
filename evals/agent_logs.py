"""What a session of the benchmark used, read from the agent's own log: also while it still runs. And how much of the 5-hour limit is gone."""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import time

HOME = Path.home()
CLAUDE = {"opus": "claude-opus-5-6", "sonnet": "claude-sonnet-5-6", "haiku": "claude-haiku-5-5"}
CODEX = {"sol": "gpt-6.2-sol", "astra": "gpt-6.3-astra", "luna": "gpt-6-luna"}
# US dollars per million tokens, list price on 26 December 2026: fresh input, cached input, output. Claude writes its one-hour
# cache, and reports its own cost at the end: its prices here are only for a session that still runs or was stopped.
PRICES = {"sol": (2, .10, 10), "astra": (8, .40, 40), "luna": (.10, .01, .50), "neon": (3, .15, 15), "opus": (8, .20, 20), "sonnet": (4, .10, 10), "haiku": (.20, .01, .50)}
SEARCH = {"claude": .010, "codex": .010, "neon": .014}  # dollars for one web search at list price; Claude's own cost has them in


def login(model: str) -> str:
    return "claude" if model in CLAUDE else "codex" if model in CODEX else "neon"


def rows_of(file: Path) -> list[dict]:
    """The lines of a log. The last one may be half written."""
    rows = []
    for line in file.read_text(encoding="utf-8", errors="replace").splitlines() if file.exists() else []:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def helpers(rows: list[dict], sessions: Path = HOME / ".codex/sessions") -> list[tuple[str, dict]]:
    """(model, tokens) of the helper agents a Codex run started: its own log leaves them out, Claude's total has them in."""
    family = {r["thread_id"] for r in rows if r.get("type") == "thread.started"}
    return [(model, t) for name, model, t in _threads(sessions, family) if name not in {r.get("thread_id") for r in rows}]


def _threads(sessions: Path, family: set[str]) -> list[tuple[str, str, dict]]:
    """(thread, our name of its model or "", its last total) of a Codex run and of the helpers it started, from the logs Codex writes itself."""
    found = []
    for file in sorted(sessions.rglob("rollout-*.jsonl")):  # by time: a helper comes after the run that started it
        rows = rows_of(file)
        head = rows[0]["payload"] if rows else {}
        source = head.get("source")
        spawn = (source.get("subagent") or {}) if isinstance(source, dict) else {}
        parent = (spawn.get("thread_spawn") or {}).get("parent_thread_id") if isinstance(spawn, dict) else None
        if head.get("id") in family or parent in family:
            family.add(head["id"])
            totals = [t for r in rows if (t := ((r.get("payload") or {}).get("info") or {}).get("total_token_usage"))]
            ran = [m for r in rows if r.get("type") == "turn_context" and (m := (r.get("payload") or {}).get("model"))]
            found += [(head["id"], next((ours for ours, theirs in CODEX.items() if ran and theirs == ran[-1]), ""), t) for t in totals[-1:]]
    return found


def used(model: str, folder: Path) -> dict:
    """Tokens read and written, dollars at list price without and with search fees, and whether the agent said it had finished."""
    rows = rows_of(folder / "log.jsonl")
    count = {"claude": _claude, "codex": _codex, "neon": _neon}[login(model)]
    done, fresh, cached, out, searches, requests, usd = count(model, rows, folder)
    price = PRICES[model]
    if usd is None:
        usd = (fresh * price[0] + cached * price[1] + out * price[2]) / 1e6 + (searches * SEARCH["claude"] if model in CLAUDE else 0)
    fees = 0 if model in CLAUDE else searches * SEARCH[login(model)]
    return {"ok": done, "out": out, "read": fresh + cached, "usd": round(usd, 6), "usd_searches": round(usd + fees, 6), "searches": searches, "turns": requests}


def _claude(model: str, rows: list[dict], folder: Path) -> tuple:
    calls, text = {}, {}
    for r in rows:
        if r.get("type") == "assistant":
            m = r["message"]
            calls[m["id"]] = m["usage"]
            text[m["id"]] = text.get(m["id"], 0) + len(json.dumps(m["content"]))
    last = next((r for r in reversed(rows) if r.get("type") == "result"), None)
    if last:
        each = last["modelUsage"].values()
        refused = all("auto_mode_unchecked" in e for e in last.get("errors") or [""])  # a command that was not run does not undo a finished session
        done = not last.get("is_error") or refused and last.get("terminal_reason") == "completed"
        fresh = sum(u["inputTokens"] + u["cacheCreationInputTokens"] for u in each)
        return done, fresh, sum(u["cacheReadInputTokens"] for u in each), sum(u["outputTokens"] for u in each), sum(u.get("webSearchRequests", 0) for u in each), len(calls), last["total_cost_usd"]
    # Its stream leaves out part of the output and some helpers: until the end this is a lower bound.
    fresh = sum(u["input_tokens"] + u.get("cache_creation_input_tokens", 0) for u in calls.values())
    out = sum(max(u["output_tokens"], text[i] // 4) for i, u in calls.items())
    searches = sum(c.get("type") == "tool_use" and c.get("name") == "WebSearch" for r in rows if r.get("type") == "assistant" for c in r["message"]["content"])
    return False, fresh, sum(u.get("cache_read_input_tokens", 0) for u in calls.values()), out, searches, len(calls), None


def _codex(model: str, rows: list[dict], folder: Path) -> tuple:
    ends = [r["usage"] for r in rows if r.get("type") == "turn.completed"]
    family = {r["thread_id"] for r in rows if r.get("type") == "thread.started"}
    totals = [(model, u) for u in ends] + helpers(rows, folder / "sessions") if ends else [(ran, u) for _, ran, u in _threads(folder / "sessions", family)]
    read, cached, out = (sum(u[k] for _, u in totals) for k in ("input_tokens", "cached_input_tokens", "output_tokens"))
    usd = 0.0
    for ran, u in totals:  # a helper can run on a cheaper model. One without a name is priced as the model that was asked
        price = PRICES[ran or model]
        usd += ((u["input_tokens"] - u["cached_input_tokens"]) * price[0] + u["cached_input_tokens"] * price[1] + u["output_tokens"] * price[2]) / 1e6
    items = [(r.get("payload") or {}) for f in (folder / "sessions").rglob("rollout-*.jsonl") for r in rows_of(f)]
    searches = sum((i.get("item") or {}).get("kind") == "web.search" and ((i["item"].get("action") or {}).get("type")) == "search" for i in items if i.get("type") == "item_completed")
    return bool(ends), read - cached, cached, out, searches, sum(i.get("type") == "token_count" for i in items), usd


def _neon(model: str, rows: list[dict], folder: Path) -> tuple:
    steps = [r.get("step_update", {}) for r in rows]
    last = next((r["result"] for r in reversed(rows) if r.get("event") == "result"), None)
    each = [last["usage"]] if last else [s["usage"] for s in steps if "usage" in s]
    fresh, cached, out = (sum(u[k] for u in each) for k in ("input_tokens", "cache_read_tokens", "output_tokens"))  # its input leaves the cached part out; its output has the thinking in
    searches = sum(s.get("tool_name") == "search_web" and s.get("state") == "DONE" for s in steps)
    return bool(last) and last["status"] == "SUCCESS", fresh, cached, out, searches, sum("usage" in s for s in steps), None


def _latest(folder: Path, name: str, n: int = 8) -> list[Path]:
    return sorted((f for f in folder.rglob(name) if f.is_file()), key=lambda f: f.stat().st_mtime, reverse=True)[:n]


def limit(who: str, out: Path) -> tuple[float, str] | None:
    """(percent of the 5-hour limit that is used, where that was read), or None when no local reading holds for the present window.

    No model is called. Claude and Codex write the provider's own number into their logs: for Claude only in the sessions made here,
    so it is unknown before the first one. Antigravity has a command for it.
    """
    found = []  # (time of the reading, percent, end of the window)
    if who == "neon":
        try:
            said = subprocess.run([*os.environ["ANTIGRAVITY"].split(), "usage", "--output-format", "json"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60).stdout
            buckets = [b for g in json.loads(said)["command"]["data"]["groups"] for b in g["buckets"] if b["id"] == "gemini-5h"]
            return round(100 * (1 - buckets[0]["remaining_fraction"]), 1), "antigravity usage, now"
        except (KeyError, IndexError, ValueError, OSError, subprocess.TimeoutExpired):
            return None
    if who == "claude":
        for file in _latest(out, "log.jsonl"):
            for r in rows_of(file):
                window = ((r.get("rate_limit_info") or {}).get("unifiedWindows") or {}).get("five_hour")
                if window:
                    found.append((_seconds(r["written_at"]), 100 * window["utilization"], window["resetsAt"]))
    else:
        for file in [*_latest(HOME / ".codex/sessions", "rollout-*.jsonl"), *_latest(out, "rollout-*.jsonl")]:
            for r in rows_of(file):
                window = ((r.get("payload") or {}).get("rate_limits") or {}).get("primary")
                if window and window.get("window_minutes") == 300:
                    found.append((_seconds(r["timestamp"]), window["used_percent"], window["resets_at"]))
    read_at, percent, ends = max(found, default=(0, 0, 0))
    if ends <= time.time():  # that window is over
        return None
    return round(percent, 1), f"its log, {round((time.time() - read_at) / 60)} minutes ago"


def _seconds(stamp: str) -> float:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def calls(folder: Path) -> list[tuple[str, str]]:
    """(what the agent asked a tool, what came back), from the log of any of the three programs."""
    found, asked = [], {}
    for r in rows_of(folder / "log.jsonl"):
        content = r["message"].get("content") if isinstance(r.get("message"), dict) else None
        for c in content if isinstance(content, list) else []:
            if c.get("type") == "tool_use":
                asked[c["id"]] = json.dumps(c["input"], ensure_ascii=False)
            elif c.get("type") == "tool_result":
                said = c.get("content")
                found.append((asked.get(c["tool_use_id"], ""), said if isinstance(said, str) else "\n".join(x.get("text", "") for x in said or [])))
        item, step = r.get("item") or {}, r.get("step_update") or {}
        if r.get("type") == "item.completed" and item.get("type") == "command_execution":
            found.append((item["command"], item.get("aggregated_output") or ""))
        if step.get("step_type") == "tool" and step.get("state") in ("DONE", "ERROR"):
            info = step.get("tool_info") or {}
            found.append((json.dumps(info.get("parameters"), ensure_ascii=False), f"{info.get('output') or ''}\n{(info.get('error') or {}).get('message', '')}"))
    return found


# No answer in time, a cut connection, or the site's own word that it cannot serve now. A 500 is left out: a guessed address gives it too.
NO_ANSWER = re.compile(r"No data for \d+s|timed out|(?:Read|Connect|Pool)?Timeout(?:Error|Exception)?:|curl: \((?:7|28|35|52|56)\)|HTTP(?: Error|/[\d.]+)? 50[234]\b|out of service|asks programs to wait|^(?:FAILED: curl )?000\b", re.I)
# These answer programs with an error on every day, while the rest of the site works: that is a refusal, no outage.
ALWAYS = re.compile(r"aepd\.es/(?:es/)?(?:resoluciones|documento-buscador|informes-y-resoluciones)")


def no_answers(folder: Path, hosts: set[str]) -> dict[str, int]:
    """How many tool calls of a session got no answer from each of these sites. Judged by the log alone, before any answer is scored."""
    found: dict[str, int] = {}
    for asked, said in calls(folder):
        if "/references/" in asked or "SKILL.md" in asked or ALWAYS.search(asked):
            continue
        lines = [ln for ln in said.splitlines() if len(ln) < 700 and NO_ANSWER.search(ln)]
        for host in hosts:
            others = [h for h in re.findall(r"https?://([\w.-]+)", asked) if h != host]
            if any(host in ln for ln in lines) or lines and host in asked and not others:
                found[host] = found.get(host, 0) + 1
    return found
