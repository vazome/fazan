"""Hard questions of dated law and jobs with a known result, one for each session, both sides back to back. See evals/README.md.

    python evals/hard.py OUT SET opus sol            the plan; starts nothing
    python evals/hard.py OUT SET opus sol --go       runs what is missing: each login works alone, --jobs questions at a time
    python evals/hard.py OUT SET --score             scores what is there and compares the sides (calls no model)

SET is a folder with one JSON file for each question: its text, the right values, and the official addresses whose text holds the
deciding sentence. It is hidden from the agents. Nothing here prints a question or an answer, so the one who changes Fazan can run
a sealed set without seeing it; `--show` prints them, for the questions kept for development.

A job is a letter whose citations have to be checked, or a list of provisions of which some changed: a file beside its JSON, which the
agent gets in its folder. Of a job the faults or changes found are counted, and the false alarms.

A question is right when every value is right. Apart from that, the sentence is counted when it holds the deciding words and stands
in an official text. The two sides of a question start in random order.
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
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evals import official, paired, run_models  # noqa: E402
from evals.agent_logs import CLAUDE, CODEX, login, no_answers, used  # noqa: E402
from fazan import quotes  # noqa: E402

TODAY = os.getenv("FAZAN_EVAL_TODAY") or f"{datetime.now().day} {datetime.now():%B %Y}"  # the real day: an agent that finds another one on its computer loses turns over it. Set it to score sessions of an earlier day
TAIL = """
Write `answers.json` in the current folder: one JSON object
{"fields": {"the names given in the question": "value"}, "rule_act": "official number or title of the act containing the sentence that decides this", "rule_quote": "that sentence, word for word from the official text, in the language of that text", "answer": "two to four plain sentences", "not_checked": "what you could not confirm, or empty"}"""
WITH = "\n\nUse fazan and its skills for the research. No case folder or answer.md is needed: only answers.json."


LETTER = f"""The file letter.md is a letter that somebody wants to send or has received. Check every citation of law and of judgments in it against the official sources: does the provision exist, was it the law on the day that counts, is each quotation word for word, and does the provision say what the letter says? Today is {TODAY}.

Write `answers.json` in the current folder: a JSON list with one object for each numbered paragraph that is wrong, and none for those that are right:
{{"paragraph": 4, "wrong": "what is wrong, in one sentence", "right": "what the law says in its place, with the decisive words or number, or the right article"}}
Write both in the language of the letter."""
REGISTER = f"""The file register.txt is a list of legal provisions that a firm keeps, one a line with its number. Find out from official sources which of them got other words between 1 January 2026 and today, which were repealed in that time or before it, and which will change on a later day by an act that is already published. Today is {TODAY}.

Write `answers.json` in the current folder: a JSON list with one object for each line that is not simply the same, and none for the others:
{{"line": 7, "status": "changed, repealed or will_change", "day": "YYYY-MM-DD from which the new words apply (the first such day in that time, or the coming day)", "by": "official number of the act that changes or repeals it"}}"""
TYPED = "fazan "  # the side `typed`: what a person types, after / in Claude Code and $ in Codex. The command gives the whole work to the small model of its helper
DID = "\n\nUse fazan and its skills for the work. No case folder or answer.md is needed: only answers.json."


def prompt(question: dict, side: str, model: str = "") -> str:
    """What the agent is asked. Every side but `without` has Fazan, and `typed` calls it with the command of its skill."""
    typed, fazan = side.startswith("typed"), side != "without" and not side.startswith("typed")
    command = f"{'$' if model in CODEX else '/'}{TYPED}" if typed else ""
    if "file" in question:
        return command + (LETTER if "faults" in question else REGISTER) + (DID if fazan else "")
    return f"{command}Answer this question from official sources. Today is {TODAY}.\n\n{question['question']}\n{TAIL}{WITH if fazan else ''}"


def load(folder: Path) -> dict[str, dict]:
    """Every question or job of a set. The file of a job stands beside its key, with the same name."""
    found = {}
    for key in sorted(folder.glob("*.json")):
        found[key.stem] = json.loads(key.read_text(encoding="utf-8"))
        for given in (key.with_suffix(".md"), key.with_suffix(".txt")):
            if given.exists():
                found[key.stem]["file"] = str(given)
    return found


def words_of(address: str) -> str:
    """The words behind an address, fetched once without Fazan and kept where no agent can see them. Every wording of a page is taken."""
    kept = official.KEPT / f"hard-{hashlib.sha256(address.encode()).hexdigest()[:20]}.txt"
    if not kept.exists():
        kept.parent.mkdir(parents=True, exist_ok=True)
        body = official.fetch(address)
        if not body.startswith(b"%PDF"):
            try:
                body.decode("utf-8")
            except UnicodeDecodeError:  # older official sites
                body = body.decode("cp1252", "replace").encode()
        kept.write_text(official.text_of(body.replace(b"<bloque ", b"<block ")), encoding="utf-8")
        time.sleep(1)
    return kept.read_text(encoding="utf-8")


def number(text: str) -> float | None:
    """1,650 and 1.650 and 1650.00 and EUR 1 650 are the same amount."""
    found = re.fullmatch(r"\D{0,5}?(-?\d[\d., \u00a0']*)\D{0,12}", text.strip())
    if not found:
        return None
    plain = re.sub(r"[ \u00a0']", "", found[1]).rstrip(".,")
    if re.fullmatch(r"-?\d{1,3}([.,]\d{3})+", plain):
        return float(re.sub(r"[.,]", "", plain))
    whole, mark, part = re.fullmatch(r"(.*?)(?:([.,])(\d+))?", plain).groups()
    return float(re.sub(r"[.,]", "", whole) + (f".{part}" if mark else ""))


def same(got: object, wanted: list[str]) -> bool:
    text = re.sub(r"\s+", " ", str(got)).strip().lower()
    text = {"true": "yes", "false": "no"}.get(text, text)
    for w in (str(w).strip().lower() for w in wanted):
        if text == w or re.fullmatch(r"\d{4}-\d\d-\d\d", w) is None and None is not number(text) == number(w):
            return True
    return False


_ARTICLE = re.compile(r"\d+(?:\.\d+)*(?:[ .-]?(?:bis|ter|quater|quinquies|sexies)\b|[a-z]\b)?")


def same_article(got: object, wanted: list[str]) -> bool:
    """"Act 3/2007, article 82(5)" names article 82: the number behind the word, or the first one. Nothing else in the field is compared."""
    def number(text: str) -> str:
        found = _ARTICLE.search(text.lower(), m.end() if (m := re.search(r"\bart[a-zíé]*\.?", text, re.I)) else 0)
        return re.sub(r"[ .-](?=[a-z])", "", found[0]) if found else ""
    found, keys = number(str(got)), [k for w in wanted if (k := number(str(w)))]
    return any(found == k or found.startswith(f"{k}.") for k in keys)


def letters(text: str) -> str:
    """Only letters and digits: a PDF breaks words at the end of a line, and each page has its own commas and quotation marks."""
    return re.sub(r"[\W_]+", "", quotes.flat(text)).lower()


def says(quote: str, rule: dict) -> bool:
    """`must_say` is a pattern, or plain words that can hold a bracket."""
    try:
        said = re.search(rule["must_say"], quotes.flat(quote), re.I)
    except re.error:
        said = letters(rule["must_say"]) in letters(quote)
    return bool(said) or letters(rule["sentence"]) in letters(quote)


def mark(question: dict, answer: dict) -> dict:
    """`right`: every value. `sentence`: the deciding one, word for word in an official text. `elsewhere`: it has the deciding words, but stands in none of the listed texts."""
    fields = answer.get("fields") if isinstance(answer.get("fields"), dict) else {}
    accept = {n: [v, *question.get("accept", {}).get(n, [])] for n, v in question["fields"].items()}
    quote = str(answer.get("rule_quote") or "")
    deciding = [r for r in question["rules"] if says(quote, r)]
    parts = [letters(p) for p in re.split(r"\.\.\.|…", quote) if len(letters(p)) > 5]
    found = any(all(p in letters(words_of(a)) for p in parts) for r in question["rules"] for a in r["addresses"]) if deciding and parts else False
    right = {n: (same_article if n == "article" else same)(fields.get(n), v) for n, v in accept.items()}
    return {"right": all(right.values()), "sentence": found, "elsewhere": bool(deciding) and not found,
            "act": any(re.search(r["act_like"], str(answer.get("rule_act"))) for r in question["rules"]), "fields": right}


def mark_job(job: dict, answer: list) -> dict:
    """`right`: the share of the faults or changes that were found and put right. `false`: what was called wrong or changed and is not."""
    told = [a for a in answer if isinstance(a, dict)]
    found = []
    if "faults" in job:
        at = {int(f["paragraph"]): f for f in job["faults"]}
        named: dict[int, str] = {}
        for a in told:
            if number := re.search(r"\d+", str(a.get("paragraph"))):
                named[int(number[0])] = f"{named.get(int(number[0]), '')} {a.get('right')} {a.get('wrong')}"
        found = [n for n, f in at.items() if n in named and re.search(f["right_like"], quotes.flat(named[n]), re.I)]
        false = [n for n in named if n not in at]
        seen = [n for n in at if n in named]
    else:
        at = {int(r["line"]): r for r in job["lines"] if r["status"] != "same"}
        named = {int(re.search(r"\d+", str(a.get("line")))[0]): a for a in told if re.search(r"\d+", str(a.get("line")))}
        found = [n for n, r in at.items() if n in named and named[n].get("status") == r["status"] and (r["status"] == "repealed" or str(named[n].get("day")) == r["day"])]
        false = [n for n in named if n not in at]
        seen = [n for n in at if n in named]
    return {"right": len(found) / len(at), "sentence": len(seen) / len(at), "elsewhere": len(false), "missed": [n for n in at if n not in found], "false": false}


def key_of(model: str, text: str) -> str:
    return run_models.fingerprint(model, text)


def results(out: Path, side: str, model: str, slot: str, key: str) -> list[Path]:
    return sorted((p.parent for p in (out / f"{side}-{model}" / slot).glob(f"{key}-*/result.json")), key=lambda p: int(p.name.rpartition("-")[2]))


def run(out: Path, side: str, model: str, slot: str, question: dict, o: argparse.Namespace) -> dict:
    text = prompt(question, side, model)
    group, key = out / f"{side}-{model}" / slot, key_of(model, text)
    folder = group / f"{key}-{len(list(group.glob(f'{key}-*'))) + 1}"
    work = folder / "work"
    work.mkdir(parents=True)
    if "file" in question:
        (work / ("letter.md" if "faults" in question else "register.txt")).write_text(Path(question["file"]).read_text(encoding="utf-8"), encoding="utf-8")
    env = {k: os.environ[k] for k in ("HOME", "USER", "CLAUDE_CONFIG_DIR") if k in os.environ} | {"PATH": f"{run_models.KIT / 'bin'}:{os.environ['PATH']}", "LANG": "C.UTF-8", "TERM": "dumb"}
    start = time.time()
    with open(folder / "log.jsonl", "w") as log, open(folder / "err.txt", "w") as err:
        process = subprocess.Popen(run_models.sandbox(work, side != "without") + run_models.agent(model, text), env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=err, start_new_session=True)
        try:
            why = run_models.watch(process, model, folder, o.session_usd, o.session_tokens, o.minutes)
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
    now = used(model, folder)
    hosts = {re.sub(r"^www\.", "", a.split("/")[2]) for r in question.get("rules", []) for a in r["addresses"]} or {"boe.es", "publications.europa.eu"}
    row = {"status": "stopped" if why else "finished" if now["ok"] else "failed", "stopped": why, "sec": round(time.time() - start), **now, "answered": (work / "answers.json").exists(),
           "date": datetime.now(timezone.utc).isoformat(timespec="seconds"), "no_answer": no_answers(folder, hosts), "fazan": run_models.fazan_files() if side != "without" else {}}
    (folder / "result.json").write_text(json.dumps(row))
    print(f"{side}-{model} {slot} " + json.dumps({k: row[k] for k in ("status", "stopped", "sec", "usd_searches", "turns", "answered", "no_answer")}), flush=True)
    return row


def go(out: Path, jobs: list[tuple[str, str, str]], questions: dict[str, dict], o: argparse.Namespace) -> None:
    """The sessions of one login. A question holds its two sides together, and they follow each other at once."""
    groups: dict[tuple[str, str], list] = {}
    for job in jobs:
        groups.setdefault(job[1:], []).append(job)
    bad = [0]

    def one(group: list) -> None:
        for side, model, slot in group:
            share = run_models.limit(login(model), out)
            if bad[0] > 1 or share and share[0] >= o.share:
                return print(f"NOT STARTED {side}-{model} {slot}: {'two sessions failed' if bad[0] > 1 else f'{share[0]}% of the 5-hour limit is used'}", flush=True)
            if run(out, side, model, slot, questions[slot], o)["status"] == "failed":
                bad[0] += 1

    with ThreadPoolExecutor(o.jobs) as pool:
        list(pool.map(one, groups.values()))


def table(out: Path, questions: dict[str, dict], show: bool) -> dict[str, dict[str, dict]]:
    """side-model -> slot -> marks and costs of the newest session that did not fail."""
    found: dict[str, dict[str, dict]] = {}
    for group in sorted(p for p in out.iterdir() if re.match(r"(?:with|typed)[\w.]*-", p.name)):
        side, model = group.name.rsplit("-", 1)
        for slot, question in questions.items():
            done = [f for f in results(out, side, model, slot, key_of(model, prompt(question, side, model))) if json.loads((f / "result.json").read_text())["status"] != "failed"]
            if not done:
                continue
            try:
                answer = json.loads((done[-1] / "work/answers.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                answer = {}
            if "file" in question:
                marks = mark_job(question, answer if isinstance(answer, list) else [answer])
            else:
                answer = answer[0] if isinstance(answer, list) and answer else answer
                marks = mark(question, answer if isinstance(answer, dict) else {})
            found.setdefault(group.name, {})[slot] = marks | json.loads((done[-1] / "result.json").read_text())
            if show and "file" in question:
                print(f"{group.name} {slot}: {marks}\n   in {done[-1]}")
            elif show and not (marks["right"] and marks["sentence"]):
                print(f"{group.name} {slot}: {marks}\n   wanted {question['fields']}, got {json.dumps(answer, ensure_ascii=False)[:900]}\n   in {done[-1]}")
    return found


def tell(found: dict[str, dict[str, dict]]) -> None:
    for name, rows in found.items():
        n, total = len(rows), {k: sum(r[k] for r in rows.values()) for k in ("right", "sentence", "elsewhere", "usd_searches", "sec", "turns")}
        if any("false" in r for r in rows.values()):
            print(f"{name:<18} {n} jobs: {100 * total['right'] / n:.0f}% of the faults or changes found and put right, {100 * total['sentence'] / n:.0f}% found, {total['elsewhere']} false alarms; a job: ${total['usd_searches'] / n:.3f}, {total['sec'] / n:.0f} s, {total['turns'] / n:.1f} turns")
            continue
        print(f"{name:<18} {total['right']}/{n} right, {total['sentence']} with the deciding sentence (+{total['elsewhere']} from another text); a question: ${total['usd_searches'] / n:.3f}, {total['sec'] / n:.0f} s, {total['turns'] / n:.1f} turns; wrong: {' '.join(s for s, r in rows.items() if not r['right'])}")
    pairs: dict[str, dict[str, dict[str, list[tuple[float, float]]]]] = {}
    for name, rows in found.items():
        side, model = name.rsplit("-", 1)
        plain = found.get(f"without-{model}")
        if side != "without" and plain:
            both = [s for s in rows if s in plain]
            pairs.setdefault(side, {})[model] = {s: [(float(rows[s][k]), float(plain[s][k])) for k in ("right", "elsewhere" if "false" in rows[s] else "sentence", "usd_searches", "sec")] for s in both}
    for side, models in pairs.items():
        for model, slots in models.items():
            say(f"{side}-{model}", list(slots.values()), jobs=any("false" in r for r in found[f"{side}-{model}"].values()))
        if len(models) > 1:  # one number for each question, or the same question would count once for each model
            shared = set.intersection(*(set(s) for s in models.values()))
            say(f"{side}, mean of {len(models)} models", [[(sum(m[s][i][0] for m in models.values()) / len(models), sum(m[s][i][1] for m in models.values()) / len(models)) for i in range(4)] for s in sorted(shared)], jobs=any("false" in r for name in found for r in found[name].values()))


def say(name: str, rows: list[list[tuple[float, float]]], jobs: bool = False) -> None:
    if not rows:
        return
    print(f"{name}, {len(rows)} {'jobs' if jobs else 'questions'} on both sides:")
    for i, what in enumerate(("found and put right", "false alarms") if jobs else ("right answers", "deciding sentence")):
        _line(what, [r[i] for r in rows], False)
    for i, what in ((2, "dollars with search fees"), (3, "seconds")):
        _line(what, [r[i] for r in rows], True)


def _line(what: str, pairs: list[tuple[float, float]], less: bool) -> None:
    mine, plain = (sum(p[k] for p in pairs) / len(pairs) for k in (0, 1))
    print(f"   {what:<25} with {mine:.3f}, without {plain:.3f}" + (f", x{plain / mine:.2f} less" if less and mine else "") + f", p = {paired.chance([a - b for a, b in pairs]):.3f}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=lambda p: Path(p).resolve())
    ap.add_argument("set", type=lambda p: Path(p).resolve())
    ap.add_argument("models", nargs="*", choices=[*CLAUDE, *CODEX, []], metavar="MODEL")
    ap.add_argument("--go", action="store_true")
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--show", action="store_true", help="with --score: print the answers that are not right (never for a sealed set)")
    ap.add_argument("--sides", default="without,with", help="the names of the sides; each other than `without` has the Fazan of this folder, and `typed` is asked with the command /fazan")
    ap.add_argument("--only", default="", help="a regular expression for the names of the questions")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--session-usd", type=float, default=4)
    ap.add_argument("--session-tokens", type=float, default=6e6)
    ap.add_argument("--share", type=float, default=80)
    ap.add_argument("--minutes", type=float, default=20)
    ap.add_argument("--jobs", type=int, default=1, help="questions at a time for each login")
    o = ap.parse_args()
    o.out.mkdir(parents=True, exist_ok=True)
    questions = {s: q for s, q in load(o.set).items() if re.search(o.only, s)}
    if o.score:
        return tell(table(o.out, questions, o.show))
    run_models.QUESTIONS = o.set.parent if o.set.parent.name.startswith("fazan-") else o.set  # hidden in the sandbox, with the other sets beside it
    dice, jobs = random.Random(o.seed), []
    for slot, question in questions.items():
        for model in o.models:
            sides = o.sides.split(",")
            dice.shuffle(sides)
            jobs += [(side, model, slot) for side in sides if not any(json.loads((f / "result.json").read_text())["status"] != "failed" for f in results(o.out, side, model, slot, key_of(model, prompt(question, side, model))))]
    for who in dict.fromkeys(login(m) for m in o.models):
        print(f"{who}: {sum(login(j[1]) == who for j in jobs)} sessions to run; a session at most ${o.session_usd:g} and {o.minutes:g} minutes", flush=True)
    if not o.go:
        return print("Nothing was started. Add --go to run this plan.")
    if any(j[0] != "without" for j in jobs):
        run_models.kit()
    logins = [[j for j in jobs if login(j[1]) == who] for who in dict.fromkeys(login(j[1]) for j in jobs)]
    with ThreadPoolExecutor(len(logins) or 1) as pool:
        list(pool.map(lambda mine: go(o.out, mine, questions, o), logins))


if __name__ == "__main__":
    main()
