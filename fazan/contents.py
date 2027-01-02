"""The list of what stands in a law, for a reader who knows the law and not the article: each provision with its line in the saved text."""

from __future__ import annotations

import re
from pathlib import Path

from fazan import eu_articles, passages, quotes
from fazan._http import EXIT_NOT_FOUND
from fazan._law import _iso_date

WHOLE = "THE WHOLE LAW"  # how the lines begin when there is a text to search in
MANY = 160  # provisions. A longer law shows its titles and chapters
WIDE = 110  # characters of a line
CHANGED = 40  # names of provisions with other words on another date
_NO_LAW = re.compile(r"(?:pre[áa]mbulo|pr|firma|fi)\b", re.I)
# The parts of a law: the annexes, and then the largest first.
_LEVELS = [re.compile(rf"(?:{words})\b", re.I) for words in ("ANEXO|ANNEXE?", "LIBRO|PART|PARTE|PARTIE|LIVRE", "T[ÍI]TULO|TITLE|TITRE", "CAP[ÍI]TULO|CHAPTER|CHAPITRE", "SECCI[ÓO]N|SECTION", "SUBSECCI[ÓO]N|SUB-?SECTION|SOUS-SECTION")]
_HEADING_ALONE = re.compile(r"(?:libro|t[íi]tulo|cap[íi]tulo|(?:sub)?secci[óo]n)\b", re.I)


def _cut(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= WIDE else text[: WIDE - 6].rpartition(" ")[0] + " [...]"


def _provisions(lines: list[str], above: int) -> list[tuple[str, int, str, str]]:
    """(key, line in the file, what it is called, its words) of each provision that is law on the day."""
    out = []
    for p in passages.read("\n".join(lines)):
        words = [line for line in lines[p.start + 1 : p.end] if line.strip() and not passages.is_note(line)]
        if not p.heading or not words or any("NOT IN FORCE" in m and not m.startswith("ACT ") for m in p.marks):
            continue
        name = re.sub(r"^### (?:\S+ — )?", "", p.heading).partition(" [")[0]
        if _NO_LAW.match(name) or _HEADING_ALONE.match(name):
            continue
        title = words[0] if words[0].lower().startswith(name.lower()) else f"{name}. {words[0]}"
        if len(words) > 1 and len(title) <= len(name) + 2:  # "Artículo 1902." alone says nothing
            title = f"{title} {words[1]}"
        out.append((p.provision, above + p.start + 1, _cut(title), "\n".join(words)))
    return out


def _articles(lines: list[str], above: int) -> list[tuple[str, int, str, str]]:
    """The same of an EU act, whose text has no marks."""
    out = []
    for name, (a, b) in eu_articles.article_lines("\n".join(lines)).items():
        called = f"{lines[a].split()[0]} {name}"
        title = next((line.strip() for line in lines[a + 1 : b] if _said(line) and line.strip().lower() not in name.split()), "")  # "bis" stands on a line of its own
        out.append((name, above + a + 1, _cut(f"{called}. {title}"), eu_articles.tidy("\n".join(lines[a + 1 : b]))))
    return out


def _said(line: str) -> bool:
    """Whether a line says something: marks of the editors such as "▼M2" do not."""
    return bool(line.strip()) and not re.match(r"\s*[▼►]\S*\s*$", line)


def _parts(lines: list[str], above: int) -> list[str]:
    """The titles and chapters with their lines. Where they are too many, without the smallest."""
    found = []
    for n, line in enumerate(lines):
        level = next((i for i, kind in enumerate(_LEVELS) if kind.match(line)), None) if len(line) < 200 else None
        if level is not None:
            title = next((x for x in lines[n + 1 : n + 4] if _said(x)), "") if len(line) < 20 else ""
            found.append((level, f"{above + n + 1} {_cut(f'{line} {title}')}"))
    for deepest in range(len(_LEVELS) - 1, 1, -1):
        larger = [x for x in found if x[0] < deepest]
        if len(found) <= MANY or not any(level for level, _ in larger):  # nothing but annexes would be left
            break
        found = larger
    return [line for _, line in found[:MANY]] + ([f"and {len(found) - MANY} more"] if len(found) > MANY else [])


def of(act: str, kind: str, events: dict[str, str], lang: str, folder: Path, dates: str = "") -> list[str]:
    """The lines to print below a comparison that was asked for without an article. events: name -> YYYYMMDD. dates: how the command named them,
    or nothing in the folder of a case, which holds them."""
    from fazan import law
    from fazan.evidence import read_source

    named = lambda day: " and ".join(f"{name} {_iso_date(day)}" if name != _iso_date(day) else name for name, d in events.items() if d == day)  # noqa: E731
    read: dict[str, tuple[Path, int, list[tuple[str, int, str, str]], list[str]]] = {}
    untold: list[str] = []
    for day in sorted(set(events.values())):
        got = law.run([kind, "text", act, "--as-of", _iso_date(day), *(["--lang", lang] if kind == "eu" else [])], out=folder / "sources")
        if got.code:
            reason = got.error.partition("ERROR: ")[2] or got.error
            untold.append(f"No text on {named(day)}: {reason}" if got.code == EXIT_NOT_FOUND else f"MISSING: the whole text on {named(day)} could not be read: {reason}")
            continue
        path = Path(got.records[-1]["path"])
        text, body = path.read_text(encoding="utf-8").splitlines(), read_source(path)[0].splitlines()
        above = len(text) - len(body)
        found = (_articles if kind == "eu" else _provisions)(body, above)
        if found:
            read[day] = path, len(text), found, _parts(body, above)
        else:
            untold.append(f"On {named(day)} no provision of it was the law")
    if not read:
        return untold
    first = min(read)
    path, size, found, parts = read[first]
    command = " ".join(filter(None, [f"fazan compare {act} ARTICLE", dates, f"--lang {lang}" if kind == "eu" and lang != "ENG" else ""]))
    out = [
        f"{WHOLE} as it stood on {named(first)} is in {path.resolve()} ({size} lines, {len(found)} provisions). Search there for the words of the question and for other words of the same meaning, read what you find, and then: {command}",
    ]
    before = {key: quotes.flat(words) for key, _, _, words in found}
    for day in sorted(read)[1:]:
        then = {key: quotes.flat(words) for key, _, _, words in read[day][2]}
        other = [_short(title) for key, _, title, _ in found if then.get(key) != before[key]] + [f"{_short(title)} (new)" for key, _, title, _ in read[day][2] if key not in before]
        out.append(f"On {named(day)}: {read[day][0].name}. " + (f"Other words or gone: {', '.join(other[:CHANGED])}{f' and {len(other) - CHANGED} more' if len(other) > CHANGED else ''}" if other else "The same words"))
    listed = [f"{at} {title}" for _, at, title, _ in found]
    return [*out, *untold, *(["Line and provision:", *listed] if len(listed) <= MANY else [f"Line and part (its {len(found)} provisions are too many to list):", *parts])]


def _short(title: str) -> str:
    """"Artículo 9" of "Artículo 9. Plazo mínimo." """
    return re.split(r"\.\s|\.$", title, maxsplit=1)[0]
