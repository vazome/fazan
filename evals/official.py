"""The official texts the scorers compare quotations with, fetched without Fazan: a plain download and a simple extraction.

    python evals/official.py              fetches what is missing (one request a second for each site)
    python evals/official.py --compare    scores every saved answer with this text and with Fazan's, and names each result that differs

evals/official_texts.json gives the addresses of each command of the answer keys, the day they were read and a checksum of the text.
The texts are kept in ~/.cache/fazan-evals-texts, which the tested agents cannot see. Needs pdftotext (poppler).
"""
from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import hashlib
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.request

HERE = Path(__file__).resolve().parent
LIST = Path(os.getenv("FAZAN_EVAL_QUESTIONS") or HERE) / "official_texts.json"
KEPT = Path.home() / ".cache/fazan-evals-texts"
AGENT = "Mozilla/5.0 (compatible; one official document, read once)"


def text_of(body: bytes, article: str = "", day: str = "99999999") -> str:
    """The words of a page or PDF. Of a consolidated act of the BOE, which comes with every version of every article: the ones of that day."""
    if body.lstrip().startswith(b"%PDF"):
        return subprocess.run(["pdftotext", "-", "-"], input=body, capture_output=True, check=True).stdout.decode("utf-8", "replace")
    page = body.decode("utf-8", "replace")
    if "<bloque " in page and "<version " in page:
        blocks = [b for b in re.findall(r"<bloque .*?</bloque>", page, re.S) if not article or re.search(rf'titulo="Art(?:[ií]culo|\.)? {re.escape(article)}[."]', b, re.I)]
        if not blocks:
            raise ValueError(f"no article {article}")
        page = ""
        for block in blocks:
            versions = [(re.search(r'fecha_vigencia="(\d+)"', v) or re.search(r'fecha_publicacion="(\d+)"', v), v) for v in re.findall(r"<version .*?</version>", block, re.S)]
            page += max(((d[1], n, v) for n, (d, v) in enumerate(versions) if d[1] <= day), default=("", 0, ""))[2]
    page = re.sub(r"<(script|style|head)\b.*?</\1>|<!--.*?-->", " ", page, flags=re.S | re.I)
    page = re.sub(r"</?(?:p|div|br|tr|td|th|li|ul|ol|table|h\d|dd|dt|dl|blockquote|texto|section)\b[^>]*>", "\n", page, flags=re.I)  # these end a line, all others stand inside a word or sentence
    return html.unescape(re.sub(r"<[^>]+>", "", page))


def fetch(address: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(address, headers={"User-Agent": AGENT, "Accept": "application/xml" if "/api/" in address else "*/*"}), timeout=60) as answer:
        return answer.read()


def text(command: tuple[str, ...]) -> str:
    """The text for a command of an answer key, from the kept copy. Stops when there is none: a missing text must not look like a wrong quotation."""
    row = json.loads(LIST.read_text(encoding="utf-8")).get(" ".join(command))
    kept = row and KEPT / f"{row.get('sha256')}.txt"
    if not kept or not kept.exists():
        raise SystemExit(f"cannot score, no official text for {' '.join(command)}: run python evals/official.py")
    found = kept.read_text(encoding="utf-8")
    if hashlib.sha256(found.encode()).hexdigest() != row["sha256"]:
        raise SystemExit(f"cannot score, the kept text for {' '.join(command)} was changed: delete {kept} and run python evals/official.py")
    return found


def get_missing() -> list[str]:
    rows = json.loads(LIST.read_text(encoding="utf-8"))
    KEPT.mkdir(parents=True, exist_ok=True)
    by_site, said = defaultdict(list), []
    for command, row in rows.items():
        if not (KEPT / f"{row.get('sha256')}.txt").exists():
            by_site[row["addresses"][0].split("/")[2]].append(command)

    def one_site(commands: list[str]) -> None:
        for command in commands:
            row = rows[command]
            article, day = re.search(r"--article (.+)$", command), re.search(r"--as-of (\d{8})", command)
            try:
                found = "\n".join(text_of(fetch(a), article[1] if article else "", day[1] if day else "99999999") for a in row["addresses"])
                if len(found.split()) < 50:
                    raise ValueError("an empty page")
            except (OSError, ValueError, subprocess.CalledProcessError) as error:
                said.append(f"NO TEXT {command}: {error}")
                continue
            finally:
                time.sleep(1)
            found = "\n".join(found.splitlines())
            new = hashlib.sha256(found.encode()).hexdigest()
            if row.get("sha256") not in (None, new):
                said.append(f"CHANGED since {row['day']}: {command}. Look at it, and at the answer key")
            row |= {"day": date.today().isoformat(), "sha256": new, "characters": len(found)}
            (KEPT / f"{new}.txt").write_text(found, encoding="utf-8")

    with ThreadPoolExecutor(12) as pool:
        list(pool.map(one_site, by_site.values()))
    LIST.write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return said


def compare() -> None:
    """Both texts under the same comparison. A difference is told and never settled here."""
    sys.path.insert(0, str(HERE.parent))
    from evals import score, score_discovery

    seen = differ = 0
    known = json.loads(LIST.read_text(encoding="utf-8"))  # a replaced question whose site is down has no text here, and is left out
    for test, module in (("dated", score), ("find", score_discovery)):
        keys = [score.KEY] if test == "dated" else [score_discovery.KEY, score_discovery.key_of(None, "2026-12-26")]
        commands = sorted({tuple(c) for key in keys for k in key for r in k.get("rules", [k]) for c in r["texts"] if " ".join(c) in known})
        plain = {c: score.official_text(c) for c in commands}
        with ThreadPoolExecutor(8) as pool:
            ours = dict(zip(commands, pool.map(score.fazan_text, commands)))
        for file in sorted((HERE / "results").rglob(f"{test}-with*.json")):
            answers = {a.get("q"): a for a in json.loads(file.read_text(encoding="utf-8"))}
            saved = json.loads((file.parent / "scores.json").read_text(encoding="utf-8")).get(file.stem.removeprefix(f"{test}-"), {}).get(test, {})
            for k in score.KEY if test == "dated" else score_discovery.key_of(saved.get("set"), file.parent.name):
                if any(" ".join(c) not in known for r in k.get("rules", [k]) for c in r["texts"]):
                    continue
                a, b = (module.score(k, answers.get(k["q"], {}), texts) for texts in (ours, plain))
                seen += 1
                if a != b:
                    differ += 1
                    quote = str(answers[k["q"]].get("rule_quote") or answers[k["q"]].get("quote"))
                    print(f"DIFFERENT {file.relative_to(HERE / 'results')} question {k['q']}: with Fazan's text {'right' if a.get('sentence', a.get('quote')) else 'wrong'}, with the plain text {'right' if b.get('sentence', b.get('quote')) else 'wrong'}: {quote[:300]}")
    print(f"{seen} saved answers compared, {differ} with another result")


if __name__ == "__main__":
    if "--compare" in sys.argv:
        sys.exit(compare())
    for line in get_missing():
        print(line)
