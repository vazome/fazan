"""The list of what stands in a law, for a reader who knows the law and not the article: each provision with its line in the saved text."""

from __future__ import annotations

import re
import shlex
from pathlib import Path

from fazan import eu_articles, passages
from fazan._law import _iso_date

MANY = 160  # provisions. A longer law shows its titles and chapters
WIDE = 110  # characters of a line
CHANGED = 40  # names of provisions with other words on another date
_NO_LAW = re.compile(r"(?:pre[áa]mbulo|pr|firma|fi)\b", re.I)
_PART = re.compile(r"(?:LIBRO|T[ÍI]TULO|CAP[ÍI]TULO|SECCI[ÓO]N|ANEXO|TITLE|CHAPTER|SECTION|ANNEX)\b", re.I)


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
        if _NO_LAW.match(name):
            continue
        title = words[0] if words[0].lower().startswith(name.lower()) else f"{name}. {words[0]}"
        if len(words) > 1 and len(title) <= len(name) + 2:  # "Artículo 1902." alone says nothing
            title = f"{title} {words[1]}"
        out.append((p.provision, above + p.start + 1, _cut(title), "\n".join(words)))
    return out


def _articles(lines: list[str], above: int) -> list[tuple[str, int, str, str]]:
    """The same of an EU act, whose text has no marks."""
    return [
        (name, above + a + 1, _cut(f"{lines[a].strip()}. {next((line for line in lines[a + 1 : b] if line.strip()), '')}"), "\n".join(lines[a + 1 : b]))
        for name, (a, b) in eu_articles.article_lines("\n".join(lines)).items()
    ]


def of(act: str, kind: str, events: dict[str, str], lang: str, folder: Path) -> list[str]:
    """The lines to print below a comparison that was asked for without an article. events: name -> YYYYMMDD."""
    from fazan import law
    from fazan.evidence import read_source

    read: dict[str, tuple[Path, int, list[tuple[str, int, str, str]], list[str]]] = {}
    failed: list[str] = []
    for day in sorted(set(events.values())):
        got = law.run([kind, "text", act, "--as-of", _iso_date(day), *(["--lang", lang] if kind == "eu" else [])], out=folder / "sources")
        if got.code:
            failed.append(f"The whole text of {_iso_date(day)} could not be read: {got.error.partition('ERROR: ')[2] or got.error}")
            continue
        path = Path(got.records[-1]["path"])
        text, body = path.read_text(encoding="utf-8").splitlines(), read_source(path)[0].splitlines()
        above = len(text) - len(body)
        read[day] = path, len(text), (_articles if kind == "eu" else _provisions)(body, above), [f"{above + n + 1} {_cut(' '.join(body[n : n + 2] if len(line) < 20 else [line]))}" for n, line in enumerate(body) if len(line) < 200 and _PART.match(line)]
    if not read:
        return failed
    first = min(read)
    path, size, found, parts = read[first]
    if not found:
        return failed
    named = lambda day: " and ".join(f"{name} {_iso_date(day)}" if name != _iso_date(day) else name for name, d in events.items() if d == day)  # noqa: E731
    dates = " ".join(shlex.quote(f"{name}={_iso_date(day)}") for name, day in events.items() if name != "today")
    out = [
        f"THE WHOLE LAW as it stood on {named(first)} is in {path.resolve()} ({size} lines, {len(found)} provisions). Search there for the words of the question and for other words of the same meaning, read what you find, and then: fazan compare {act} ARTICLE {dates}".rstrip(),
    ]
    for day in sorted(read)[1:]:
        then = {key: words for key, _, _, words in read[day][2]}
        before = {key: words for key, _, _, words in found}
        other = [_short(title) for key, _, title, words in found if then.get(key) != words] + [f"{_short(title)} (new)" for key, _, title, _ in read[day][2] if key not in before]
        out.append(f"On {named(day)}: {read[day][0].name}. " + (f"Other words or gone: {', '.join(other[:CHANGED])}{f' and {len(other) - CHANGED} more' if len(other) > CHANGED else ''}" if other else "The same words"))
    listed = [f"{at} {title}" for _, at, title, _ in found]
    return [*out, *failed, "Line and provision:" if len(listed) <= MANY else f"Line and part (its {len(found)} provisions are too many to list):", *(listed if len(listed) <= MANY else parts[:MANY])]


def _short(title: str) -> str:
    """"Artículo 9" of "Artículo 9. Plazo mínimo." """
    return re.split(r"\.\s|\.$", title, maxsplit=1)[0]
