"""Find the article that decides a question, as it stood on a day, when nobody knows the law: `fazan find`.

Two steps, both live. The BOE is asked once for the laws whose title has any of the words, and they are ranked here. Then the best few
are read, each in one request with all its wordings, and the articles in force on the day are ranked by the words of the question.
Nothing is stored beside the texts that were read, and no list of laws is collected."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
import math
from pathlib import Path
import re

from fazan import audit, cited, kit, law
from fazan._http import EXIT_NOT_FOUND, EXIT_OK, EXIT_UPSTREAM, EXIT_USAGE, die, run_cache, with_ctx
from fazan._law import _iso_date
from fazan.act import recognise

TOOL = "fazan"
MOST_TITLES = 1000
READ = 5  # laws read for one question
SHOWN = 10
SAID = 260  # characters of the sentence shown of an article
LAWS_OF_SPAIN = 12500  # about as many as the BOE has in consolidated form: what a rare word is measured against
# Words that stand in the title of every second act, or that only join others: they find nothing.
_COMMON = frozenset(
    "de la el los las del y o u e en a por para con que se un una unos unas su sus al lo como sobre entre sin no es son ser ley real decreto orden resolucion reglamento regulan regula"
    " regulador reguladora aprueba establecen establece disposiciones normas norma general medidas determinadas materia ante desde hasta este esta estos estas si ya cual cuales donde cuando".split()
)


@dataclass
class Hit:
    score: float
    act: str
    title: str
    key: str  # the block of the BOE, such as a18, or the article of an EU act
    name: str
    since: str
    wordings: int
    said: str


def stems(text: str) -> list[str]:
    """The words that can find something, without accents and endings: pensiones and pensión are one."""
    return [w[:6].rstrip("s") if len(w) < 7 else w[:6] for w in re.findall(r"[a-z0-9ñ]{3,}", cited.plain(text)) if w not in _COMMON]


def title_query(words: str) -> str:
    """Any of these words in the title, with any ending."""
    plain = list(dict.fromkeys(w for w in re.findall(r"[a-z0-9ñ]{3,}", cited.plain(words)) if w not in _COMMON))
    return " OR ".join(f"titulo:{(w[:-1] if w.endswith('s') else w)}*" if len(w) > 4 else f"titulo:{w}" for w in plain)


def rank_titles(found: list[dict[str, str]], title: str, words: str) -> list[tuple[float, str, str]]:
    """(score, number, title) of each law, the best first. The words of the question help a little: a title often has one of them."""
    wanted, also = set(stems(title)), set(stems(words))
    docs = [(r["id"], r["titulo"], set(stems(r["titulo"]))) for r in found]
    common = Counter(w for *_, has in docs for w in has)
    rare = lambda w: math.log(1 + LAWS_OF_SPAIN / (1 + common[w]))  # noqa: E731
    usual = sum(len(has) for *_, has in docs) / max(1, len(docs)) or 1
    out = [((sum(map(rare, wanted & has)) + 0.5 * sum(map(rare, (also - wanted) & has))) / (0.6 + 0.4 * len(has) / usual), number, name) for number, name, has in docs]
    return sorted((x for x in out if x[0] > 0), key=lambda x: (-x[0], x[1]))


def rank_articles(laws: list[audit.Law], words: str, day: str, weight: dict[str, float]) -> list[Hit]:
    """The articles in force on the day, by the words they share with the question (BM25; a heading counts twice)."""
    docs = []
    for act in laws:
        for name, wordings in act.articles.items():
            key, _, called = name.partition("\t")
            then = audit._on(wordings, day)
            if not then or then[-1].gone or len(then[-1].lines) < 1 or key == "pr" or re.match(r"(?:cap[ií]tulo|t[ií]tulo|secci[oó]n|libro|subsecci[oó]n|\[?pre[aá]mbulo|\[?firma)", called.strip("[ "), re.I):
                continue
            lines = then[-1].lines
            counts = Counter(stems(" ".join(lines))) + Counter(stems(lines[0]))
            docs.append((act, key, called, then[-1], len(wordings), counts, sum(counts.values())))
    usual = sum(d[-1] for d in docs) / max(1, len(docs)) or 1
    common = Counter(w for d in docs for w in d[-2])
    wanted = list(dict.fromkeys(stems(words)))
    hits = []
    for act, key, called, w, many, counts, size in docs:
        score = sum(math.log(1 + (len(docs) - common[t] + 0.5) / (common[t] + 0.5)) * counts[t] * 2.2 / (counts[t] + 1.2 * (0.25 + 0.75 * size / usual)) for t in wanted if counts[t])
        if score:
            heading = " ".join(w.lines[0].split())
            name = heading if cited.plain(heading).startswith(cited.plain(called)[:8]) else f"{called}. {heading}"
            hits.append(Hit(score * weight.get(act.id, 1.0), act.id, act.title, key, name[:110], w.since(), many, _sentence(w.lines[1:] or w.lines, wanted)))
    return sorted(hits, key=lambda h: -h.score)


def _sentence(lines: list[str], wanted: list[str]) -> str:
    """The sentence that shares most with the question."""
    parts = [s for line in lines for s in re.split(r"(?<=[.;:])\s+(?=[A-ZÁÉÍÓÚa-z]\)?)", line) if s.strip()]
    best = max(parts, key=lambda s: len(set(stems(s)) & set(wanted)), default="")
    return best if len(best) <= SAID else best[: SAID - 3].rsplit(" ", 1)[0] + "..."


def cmd_find(a: argparse.Namespace) -> None:
    words, title = " ".join(a.words), a.title or " ".join(a.words)
    try:
        day = date.fromisoformat(a.on).strftime("%Y%m%d") if a.on else f"{date.today():%Y%m%d}"
    except ValueError:
        die(f"--on {a.on!r}: write a real date as YYYY-MM-DD", EXIT_USAGE, tool=TOOL)
    if not stems(words):
        die("give words that the article itself would use, in the language of the law", EXIT_USAGE, tool=TOOL)
    asked = [(number, act) for given in a.law or [] for number in kit._spelled(given)[:1] if (act := recognise(number))]
    if a.law and (len(asked) < len(a.law) or any(act.source not in ("boe", "eu") for _, act in asked)):
        die("--law takes the number of a Spanish or an EU law, such as BOE-A-1994-26003 or 32016R0679", EXIT_USAGE, tool=TOOL)
    out = Path(a.folder) / "sources"
    others: list[tuple[float, str, str]] = []
    with run_cache():
        if asked:
            read, weight = [act.id for _, act in asked], {}
        else:
            if not (query := title_query(title)):
                die("give words of the title of the law: --title \"arrendamientos urbanos\"", EXIT_USAGE, tool=TOOL)
            got = law.run(["boe", "search", "--raw", query, "--limit", str(MOST_TITLES)])
            if got.code not in (EXIT_OK, EXIT_NOT_FOUND):
                die(f"the BOE could not be asked, so this says nothing on whether there is such a law: {got.error.partition('ERROR: ')[2] or got.error}", EXIT_UPSTREAM, tool=TOOL)
            ranked = rank_titles(got.records, title, words)
            if not ranked:
                die("no law of Spain has one of these words in its title. Try others with --title: the words of the title, not those of the facts. EU law: `fazan search --eu WORDS`", EXIT_NOT_FOUND, tool=TOOL)
            read, others = [x[1] for x in ranked[: a.laws]], ranked[a.laws : a.laws + 8]
            weight = {number: 0.5 + 0.5 * score / ranked[0][0] for score, number, _ in ranked[: a.laws]}
        kit._own_folder(out)
        load = lambda number: audit._spain(number, out, law.run) if number.startswith("BO") else audit._eu(number, a.lang, {"day": day}, out, law.run)  # noqa: E731
        with ThreadPoolExecutor(3) as pool:
            laws = list(pool.map(with_ctx(load), read))
    hits = rank_articles(laws, f"{words} {a.title or ''}", day, weight)[: a.limit]
    print("\n".join(report(hits, laws, others, day, a.folder)))
    raise SystemExit(EXIT_OK if hits else EXIT_UPSTREAM if any(act.unread for act in laws) else EXIT_NOT_FOUND)


def report(hits: list[Hit], laws: list[audit.Law], others: list[tuple[float, str, str]], day: str, folder: str) -> list[str]:
    title = lambda text: text if len(text) < 150 else f"{text[:60]} ... {text[-80:]}"  # noqa: E731
    out = [f"Laws read as they stood on {_iso_date(day)}:"]
    for act in laws:
        out.append(f"  {act.id}  {title(act.title)}" + (f"  NOT READ: {act.unread[:200]}" if act.unread else "  NOTHING IN FORCE THAT DAY" if not any(audit._on(w, day) for w in act.articles.values()) else ""))
    if hits:
        out += ["", "Their articles that share most words with yours, the best first. A list to choose from, no answer:"]
        for n, h in enumerate(hits, 1):
            out += [f"{n}. {h.act} {h.key}  {h.name} ({h.since}" + (f"; {h.wordings} wordings" if h.wordings > 1 else "") + ")", f"   \"{h.said}\""]
        out += ["", f"Read the right one with its rules on time before you answer: fazan compare {hits[0].act} {hits[0].key} day={_iso_date(day)}"]
    else:
        out += ["", "No article in force that day has these words."]
    if others:
        out += ["Not the right law? Other titles with your words: " + "; ".join(f"{number} {title(name)[:110]}" for _, number, name in others), "Read one with --law NUMBER, or give other words of the title with --title."]
    return out
