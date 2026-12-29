"""Score answers to evals/dated_law.md by program: `python evals/score.py answers.json [more.json ...]`.

Per question: every field right, the right act named for the deciding sentence, and that sentence word for word in the
official text of that act. Nobody's opinion is asked. It does not measure whether the explanation is good.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evals import official  # noqa: E402
from fazan import _law, quotes  # noqa: E402

KEY = json.loads((Path(os.getenv("FAZAN_EVAL_QUESTIONS") or ROOT / "evals") / "dated_law.json").read_text(encoding="utf-8"))


def official_text(command: tuple[str, ...]) -> str:
    """The official words, fetched without Fazan: a quotation copied from Fazan is not compared with Fazan."""
    return quotes.flat(official.text(command))


def fazan_text(command: tuple[str, ...]) -> str:
    """The same document as Fazan saves it, only for `official.py --compare`. Read from the folder: what a command prints may change."""
    with tempfile.TemporaryDirectory() as folder:
        run = subprocess.run([sys.executable, "-m", f"fazan.{command[0]}", *command[1:], "--out", folder], cwd=ROOT, capture_output=True, text=True, timeout=240)
        if run.returncode:
            raise SystemExit(f"no text from Fazan for {' '.join(command)}: {run.stderr.strip()[-300:]}")
        return quotes.flat(saved_words(Path(folder)))


def saved_words(folder: Path) -> str:
    """The text of the document that a command of Fazan put into this folder: its .md, or else its PDF."""
    files = sorted((p for p in folder.iterdir() if p.suffix in (".md", ".pdf", ".xml", ".html", ".txt")), key=lambda p: (p.suffix == ".md", p.stat().st_mtime_ns))
    return _law.pdf_text(files[-1].read_bytes()) if files[-1].suffix == ".pdf" else files[-1].read_text(encoding="utf-8")


def act_id(value: object) -> str:
    """The first official identifier in what the answer gives."""
    text = str(value).upper()
    found = re.search(r"BOE-A-\d{4}-\d+|\b[03]\d{4}[A-Z]\d{4}", text)
    if found:
        return re.sub(r"^0", "3", found[0])
    cets = re.search(r"\bC?ETS[\s:]*(?:NO\.?\s*)?(\d{1,3})\b", text)
    return f"CETS {int(cets[1])}" if cets else ""


def same(name: str, got: object, wanted: str) -> bool:
    if name.endswith("_act"):
        return act_id(got) == wanted
    text = str(got).strip().lower()
    return {"true": "yes", "false": "no"}.get(text, text) == wanted


def tidy(text: str) -> str:
    """Without what a saved page adds to the words: the bars of a table, and a space left before a comma or stop."""
    return re.sub(r"\s+(?=[,.;:)])", "", re.sub(r"\s*\|[\s|]*", " ", text))


NOTE = re.compile(r"(?<=[^\W\d_]{3})\d{1,2}(?=[\s,.;:)]|$)")  # the number of a footnote, stuck to the word before it


def quoted(text: str, quote: object, must_say: str) -> bool:
    """Whether the quotation stands word for word in the text, holds the deciding words, and is long enough to be one."""
    return _quoted(text, quote, must_say) or _quoted(NOTE.sub("", text), quote, must_say)


def _quoted(text: str, quote: object, must_say: str) -> bool:
    text, flat = tidy(text), tidy(quotes.flat(str(quote or ""))).strip(" \"'.,;:-")
    flat = re.sub(r"^\d{1,2}\.\s+", "", flat)  # the number of a list is not in the text of a saved page
    parts = [p.strip() for p in re.split(r"[\[(]?\s*(?:\.\.\.|…)\s*[\])]?", flat) if p.strip()]
    if sum(map(len, parts)) < 15 or not re.search(must_say, flat, re.I):
        return False
    at = 0
    for part in parts:
        found = quotes.find_bounded(text, part, at)
        if found < 0:  # a quotation may start with a capital that the middle of a sentence does not have
            found = quotes.find_bounded(text, part[0].swapcase() + part[1:], at)
        if found < 0:
            return False
        at = found + len(part)
    return True


def score(key: dict, answer: dict, texts: dict[tuple[str, ...], str]) -> dict:
    fields = answer.get("fields") if isinstance(answer.get("fields"), dict) else {}
    named = act_id(answer.get("rule_act"))
    quote = answer.get("rule_quote")
    exact = any(
        named in (rule["act"], *key.get("also_acts", [])) and quoted(texts[command], quote, rule["must_say"])
        for rule in key["rules"]
        for command in map(tuple, rule["texts"])
    )
    return {
        "q": key["q"],
        "fields": all(same(n, fields.get(n), v) for n, v in key["fields"].items()),
        "rule_act": named in (*(r["act"] for r in key["rules"]), *key.get("also_acts", [])),
        "sentence": exact,
    }


def main() -> None:
    commands = sorted({tuple(c) for k in KEY for r in k["rules"] for c in r["texts"]})
    with ThreadPoolExecutor(4) as pool:
        texts = dict(zip(commands, pool.map(official_text, commands)))
    for name in sys.argv[1:]:
        answers = {a["q"]: a for a in json.loads(Path(name).read_text(encoding="utf-8"))}
        rows = [score(k, answers.get(k["q"], {}), texts) for k in KEY]
        for row in rows:
            print(name, json.dumps(row))
        print(name, ", ".join(f"{part} {sum(r[part] for r in rows)}/{len(rows)}" for part in ("fields", "rule_act", "sentence")), f"| all three {sum(r['fields'] and r['rule_act'] and r['sentence'] for r in rows)}/{len(rows)}")


if __name__ == "__main__":
    main()
