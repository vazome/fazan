"""Compare quotations with the texts saved in a folder: `fazan quotes`. It needs no case, and it asks no site (with --law it does: history.py).

It says where the words stand and on which dates they were the law, or which words of the law come nearest. Whether the sentence
supports what is said with it is not checked, and neither is the choice between two wordings."""
from __future__ import annotations

from collections.abc import Iterator
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import sys
from typing import Any

from fazan import cited, passages, quotes
from fazan.stored import Problem, load_manifest, read_source

# The fields of a JSON file that hold quotations, and those that only say where one comes from: "quote", "source_sentence"; not "quote_url".
_QUOTE = re.compile(r"quot(?:e[sd]?|ations?)|sentences?|citas?|zitate?|passages?|verbatim", re.I)
_TEXT = re.compile(r"text|words?|wording|texto|palabras|content", re.I)
_ABOUT = re.compile(r"urls?|uri|links?|sources?|ids?|refs?|files?|paths?|lang(?:uage)?|pages?|lines?|dates?|counts?|articles?|acts?|titles?", re.I)
NEAR = 0.6  # of the words in common: below this a passage says something else


def asked(given: list[str]) -> list[str]:
    """The quotations: each argument is one, or a file of them. `-` reads the standard input."""
    found: list[str] = []
    for word in given:
        path = Path(word)
        if word == "-":
            found += in_text(sys.stdin.read())
        elif len(word) < 250 and "\n" not in word and path.is_file():
            text = path.read_text(encoding="utf-8")
            found += in_text(text, json_file=path.suffix in (".json", ".jsonl"))
        else:
            found.append(word)
    return list(dict.fromkeys(f for f in found if f.strip()))


def in_text(text: str, *, json_file: bool = False) -> list[str]:
    if json_file or text.lstrip()[:1] in ("[", "{"):
        for parts in ([text], [line for line in text.splitlines() if line.strip()]):  # one value, or one in each line
            try:
                return list(_strings([json.loads(part) for part in parts]))
            except ValueError:
                pass  # a draft can begin with a bracket too
    return [words for *_, words, short in quotes._read_quotes(quotes._pin_links(text)[0]) if not short]


def _strings(value: Any, named: bool = False) -> Iterator[str]:
    if isinstance(value, str) and named:
        yield value
    elif isinstance(value, str):
        yield from in_text(value) if value.lstrip()[:1] not in ("[", "{") else ()
    elif isinstance(value, dict):
        last = {name: (re.findall(r"[A-Z]+(?=[A-Z][a-z]|[\W\d_]|$)|[A-Z]?[^\W\d_A-Z]+", name) or [""]) for name in value}  # its words: "source_sentence", "sourceSentence", "quoteURL", "QUOTE"
        about = {name for name, words in last.items() if _ABOUT.fullmatch(words[-1])}
        quotes_here = {name for name, words in last.items() if name not in about and any(map(_QUOTE.fullmatch, words))}
        if named and not quotes_here:  # {"quotes": [{"article": "9", "text": "..."}]}
            quotes_here = {name for name, words in last.items() if _TEXT.fullmatch(words[-1])} or set(value) - about
        for name, inner in value.items():
            yield from _strings(inner, name in quotes_here)
    elif isinstance(value, list):
        for inner in value:
            yield from _strings(inner, named)


def _texts(folder: Path) -> list[tuple[str, str, dict[str, Any]]]:
    """(file, its text, its record) of everything saved here. A file that was changed by hand is left out, and told."""
    out = []
    for name in load_manifest(folder):
        if (folder / name).suffix != ".md" or not (folder / name).is_file():
            continue
        try:
            body, record = read_source(folder / name)
        except Problem as problem:
            print(f"NOT READ {name}: {problem}", file=sys.stderr)
            continue
        above = len((folder / name).read_text(encoding="utf-8").splitlines()) - len(body.splitlines())  # our header: the line numbers are those of the file
        out.append((name, body, {**record, "above": above}))
    return out


def _place(name: str, body: str, record: dict[str, Any], line: int) -> tuple[str, str]:
    """(the provision and the dates of its wording, the file and line)"""
    here = passages.at(passages.read(body), line)
    act = here.act or str(record.get("celex") or record.get("id") or name)
    title = re.sub(r"^### (?:\S+ — )?", "", here.heading).partition(" [")[0]
    title = re.sub(rf"^(?:{re.escape(act)}|0\d{{4}}[A-Z]\d{{4}}-\d{{8}})\s+", "", title)
    called = {day: event for event, day in {**(record.get("events") or {}), "today": record.get("today")}.items()}
    days = ", ".join(f"{called.get(d, '')} {d[:4]}-{d[4:6]}-{d[6:]}".strip() for d in here.days)
    return f"{act}{f', {title}' if title else ''}{passages.plain_marks(here.heading)}" + (f", compared for {days}" if days else ""), f"{name} line {record['above'] + line + 1}"


def look(quote: str, texts: list[tuple[str, str, dict[str, Any]]]) -> tuple[bool, list[str]]:
    """(whether the words stand in a saved text, what to say about them)"""
    found: dict[str, str] = {}
    why = ""
    act = lambda record: re.sub(r"^0(?=\d{4}[A-Z])", "3", re.sub(r"R\(\d+\)$|-\d{8}$", "", str(record.get("celex") or "")))  # noqa: E731
    pairs: dict[str, list[tuple[str, str]]] = {}  # an act -> what its corrigenda replace, in whatever file they were saved
    for name, body, record in texts:
        pairs.setdefault(act(record) or name, []).extend(quotes.corrected_pairs(body))
    for name, body, record in texts:
        try:
            lines = quotes.locate_all(body, quote)
            quotes.not_corrected(quote, pairs[act(record) or name], body)
            for line in lines:
                found.setdefault(*_place(name, body, record, line))
        except quotes.Superseded as problem:  # also when another saved text, without the correction, has the words
            return False, [f"{problem} ({name})"]
        except Problem as problem:
            why = why if str(problem).startswith("not found") else str(problem)
    if found:
        return True, [f"{where}, {at}" for where, at in found.items()]
    if why:
        return False, [why]
    near = nearest(quote, texts)
    return False, near or ["no saved text has words like these: fetch the law first, or it says something else"]


def nearest(quote: str, texts: list[tuple[str, str, dict[str, Any]]]) -> list[str]:
    """The passage that shares most words with a quotation that is not there, and the words that differ."""
    wanted = quotes.flat(quote).split()
    alike = lambda words: [cited.plain(w).strip(".,;:") or w for w in words]  # noqa: E731  # an accent or a comma makes no other passage the nearest
    bag = set(alike(wanted))
    best: tuple[float, str, str, dict[str, Any], int, list[str]] | None = None
    for name, body, record in texts:
        for n, line in enumerate(body.splitlines()):
            words = quotes.flat(line).split()
            if not words or line.startswith("#") or len(bag & set(alike(words))) < NEAR * len(bag):
                continue
            pairs = SequenceMatcher(None, alike(wanted), alike(words), autojunk=False).get_matching_blocks()
            share = sum(p.size for p in pairs) / len(wanted)
            if best is None or share > best[0]:
                real = [p for p in pairs if p.size]
                before, after = (real[0].a, len(wanted) - real[-1].a - real[-1].size) if real else (0, 0)  # words at its ends that differ
                best = (share, name, body, record, n, words[max(0, real[0].b - before) : real[-1].b + real[-1].size + after] if real else [])
    if best is None or best[0] < NEAR:
        return []
    _, name, body, record, line, words = best
    changes = [f"{' '.join(wanted[a:b]) or '(nothing)'!r} is {' '.join(words[c:d]) or '(nothing)'!r} there" for op, a, b, c, d in SequenceMatcher(None, wanted, words, autojunk=False).get_opcodes() if op != "equal"]
    where, at = _place(name, body, record, line)
    return [f"nearest: {where}, {at}", *(f"  {c}" for c in changes[:6]), f"  there: \"{' '.join(words)[:600]}\""]


def report(given: list[str], folder: Path) -> tuple[list[str], int]:
    """(lines to print, how many quotations are not there)"""
    texts = _texts(folder)
    out, missing = [], 0
    for n, quote in enumerate(wanted := asked(given), 1):
        there, said = look(quote, texts)
        missing += not there
        out.append(f"{n} {'FOUND word for word' if there else 'NOT FOUND'}: \"{quotes.flat(quote)[:70]}{'...' if len(quotes.flat(quote)) > 70 else ''}\"")
        out += [f"    {line}" for line in said[:6 if there else 9]]
    if not wanted:
        return ["No quotation found in what was given. Give the words themselves, or a file with quotations in quotation marks."], 1
    out.append(f"{len(wanted) - missing} of {len(wanted)} stand word for word in the texts of {folder}/." + ("" if missing else " Whether each supports its claim is for the reader."))
    acts = list(dict.fromkeys(re.findall(r"(?m)^ {4}(?:nearest: )?(BOE-A-\d{4}-\d+)", "\n".join(out))))
    if acts and (missing or any("newer wording" in line for line in out)):
        out.append(f"Until when these words were the law, and who changed them: the same command with {' '.join(f'--law {act}' for act in acts[:3])}")
    return out, missing
