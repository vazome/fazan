"""How much text Fazan puts in front of an agent, without a model and without the network: `python evals/text_size.py [--save]`.

Measured: every skill file, the help pages agents opened in the rounds of December 2026, and what a few commands print about an
invented law. Compared with evals/text_size.json. It fails when one of them grew by a tenth and by more than 400 characters, or the
text of a usual session (`SESSION`) by a twentieth. If the growth is wanted, save the new numbers with the change that made it.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
SAVED = ROOT / "evals/text_size.json"
SKILLS = ROOT / ".agents/skills"
HELP = ("", "search", "compare", "deadline", "law", "stats", "law boe text", "law boe search", "law eu text", "law eu search", "law hudoc search", "law es tc", "law es aepd search", "law un search", "coi ecoi search")
# What a plain question loads since January 2027. A case adds CASE.
SESSION = ("skill fazan-legal-research/SKILL.md", "skill fazan-legal-sources/SKILL.md", "help compare", "print compare, one article", "print compare, 20 articles")
CASE = ("skill fazan-legal-research/references/case.md", "skill fazan-legal-research/references/answering.md", "skill fazan-legal-sources/references/spain.md", "skill fazan-legal-sources/references/eu.md")
PER_TOKEN = 2.3  # characters: both skills were 14,303 tokens for Opus on 29 December 2026


def measure() -> dict[str, int]:
    from fazan._http import Call
    from test_kit import Kit

    sizes = {f"skill {p.relative_to(SKILLS)}": len(p.read_text(encoding="utf-8")) for p in sorted(SKILLS.rglob("*.md"))}
    case = Kit("run_kit")  # the invented law of the tests
    case.setUp()
    try:
        with mock.patch.dict(os.environ, {"COLUMNS": "100"}):
            for page in HELP:
                code, out, _ = case.run_kit(*page.split(), "--help")
                if code or not out:
                    raise SystemExit(f"no help for: fazan {page}")
                sizes[f"help {page}".strip()] = len(out)

            def printed(name: str, *args: object) -> None:
                _, out, err = case.run_kit(*args)
                sizes[f"print {name}"] = len((out + err).replace(str(case.case.parent), ""))

            printed("new", "new", case.case, "order=2025-12-02", "reply=2026-08-11")
            record = case.store()
            with mock.patch("fazan.law.run", lambda args, out: Call([{**record, "article": args[4]}])):
                printed("compare, one article", "compare", "--case", case.case, "BOE-A-2009-1", "29")
                printed("compare, 20 articles", "compare", "--case", case.case, "BOE-A-2009-1", *map(str, range(1, 21)))
    finally:
        case.doCleanups()
    return sizes


def grown(old: dict[str, int], new: dict[str, int]) -> list[str]:
    """What grew too much. A new file or page alone is no growth: it counts once a session has to read it."""
    found = [f"{name}: {old[name]:,} -> {size:,} characters" for name, size in new.items() if name in old and size > 1.1 * old[name] and size > old[name] + 400]
    before, now = (sum(sizes.get(n, 0) for n in SESSION) for sizes in (old, new))
    found += [f"a case: {was:,} -> {is_now:,} characters" for was, is_now in [[sum(sizes.get(n, 0) for n in CASE) for sizes in (old, new)]] if was and is_now > 1.05 * was]
    return found + ([f"a usual session: {before:,} -> {now:,} characters, about {round((now - before) / PER_TOKEN):,} tokens more"] if now > 1.05 * before else [])


def main() -> None:
    new = measure()
    if "--save" in sys.argv:
        SAVED.write_text(json.dumps(new, indent=1) + "\n")
    old = json.loads(SAVED.read_text())
    for name in SESSION:
        print(f"{name:<52} {new[name]:>7,} characters, saved {old.get(name, 0):>7,}")
    total = sum(new[n] for n in SESSION)
    print(f"a usual session: {total:,} characters, about {round(total / PER_TOKEN):,} tokens")
    if bad := grown(old, new):
        raise SystemExit("GREW: " + "; ".join(bad))


if __name__ == "__main__":
    main()
