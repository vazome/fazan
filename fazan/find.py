"""Find the article that decides a question, as it stood on a day, when nobody knows the law: `fazan find`.

Three steps, all live. The BOE is asked for the laws whose title has the words of a guess, and they are ranked here. It is asked too which
laws have a group of rare terms in their text, as the article itself would say them: few laws do, and that finds the law whose title nobody
knows, also one of last month. Single words, without groups, are looked for in pairs. Then the best few are read, each in one request with
all its wordings, and the articles in force on the day are ranked by the words of the question.
Nothing is stored beside the texts that were read, and no list of laws is collected."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from itertools import combinations
import math
from pathlib import Path
import re

from fazan import audit, cited, kit, law
from fazan._http import Call, EXIT_NOT_FOUND, EXIT_OK, EXIT_UPSTREAM, EXIT_USAGE, die, run_cache, with_ctx
from fazan._law import _iso_date
from fazan.act import recognise

TOOL = "fazan"
MOST_TITLES = 1000
FEW = 12  # titles with two of the words: below this, those with one are asked for too
READ = 5  # laws read for one question
READ_REGION = (4, 2)  # of the region that a guess names, and of the State
OTHERS = (40, 20)  # titles shown of the laws that were not read: of the region, or of all where none is named, and then of the State
# Of 80 questions, with the words and guesses of Haiku, on 2 January 2027: the right law was among those read for 50%, and for 79% with this list.
# With the laws found by their text it was 55% and 85%.
TELLING = 5  # words of the question that are looked for in pairs: the first ones, without those that stand everywhere
WINDOW = 40  # how many words may stand between two of them
TOO_MANY = 400  # laws that have a pair: then it tells nothing
READ_BY_TEXT, OTHERS_BY_TEXT = 3, 15
OTHERS_BY_GROUPS = 20  # titles shown of the laws that were not read
GROUPS = 5  # of terms, one request each
TERMS = 3  # of a group: with more, hardly a law has them all
GROUP_TELLS = 200  # laws that have all terms of a group: then it tells nothing
REGION_UNNAMED = 0.6  # of the score of a region's law, when no guess names a region
READ_BY_GROUPS = 6  # laws
TITLE_COUNTS = 2  # how much more a title counts than the text. Of 42 questions, with the guesses of a strong and of a small model, the right law
# was among the first five for 39 and 39. With titles alone it was for 33 and 32, and with groups alone for 34 and 28. On 2 January 2027.
# How a region is called in a guess -> the word of its department at the BOE, which finds all its laws
REGIONS = {
    "andaluc": "andalucia", "aragon": "aragon", "asturi": "asturias", "balear": "balears OR departamento:baleares", "canari": "canarias", "cantabr": "cantabria", "mancha": "mancha", "leon": "leon",
    "catal": "cataluna", "extrem": "extremadura", "gali|galleg": "galicia", "rioj": "rioja", "madrid": "madrid", "murcia": "murcia", "navarr": "navarra", "vasc|euskadi": "vasco", "valencia": "valenciana",
}
SHOWN = 10
SAID = 260  # characters of the sentence shown of an article
LAWS_OF_SPAIN = 12500  # about as many as the BOE has in consolidated form: what a rare word is measured against
# Words that stand in the title of every second act, or that only join others: they find nothing.
_COMMON = frozenset(
    "de la el los las del y o u e en a por para con que se un una unos unas su sus al lo como sobre entre sin no es son ser ley real decreto orden resolucion reglamento regulan regula"
    " regulador reguladora aprueba establecen establece disposiciones normas norma general medidas determinadas materia ante desde hasta este esta estos estas si ya cual cuales donde cuando".split()
)


Found = tuple[float, str, str]  # score, number and title of a law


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


_ENDINGS = re.compile(
    r"(?:amientos?|imientos?|aciones|acion|uciones|ucion|adoras?|adores|ador|ancias?|encias?|mente|idades|idad|ivas?|ivos?|ables?|ibles?|istas?|icas?|icos?|osas?|osos?|antes?"
    r"|adas?|ados?|idas?|idos?|ando|iendo|ales|al|ar|er|ir|es|as|os|a|o|e|s)$"
)


def stem(word: str) -> str:
    """A Spanish word without its ending: autorización, autorizar and autorizado are one, autoridad is another."""
    cut = _ENDINGS.sub("", word)
    return cut if len(cut) >= 4 else re.sub(r"(?<=[^aeiou])es$|s$", "", word) if len(word) > 3 else word


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9ñ]{3,}", cited.plain(text)) if w not in _COMMON]


def stems(text: str) -> list[str]:
    """The words that can find something, without accents and endings."""
    return [stem(w) for w in _words(text)]


def title_query(words: str, together: int = 2) -> str:
    """For the BOE: laws with so many of these words in the title, or in the name of who made them, as a region does not always stand in the title."""
    each = [f"(titulo:{s}{'*' if len(s) > 3 else ''} OR departamento:{w})" for s, w in {stem(w): w for w in _words(words)}.items()]
    return " OR ".join(f"({' AND '.join(some)})" for some in combinations(each, min(together, len(each)))) if each else ""


def _about(record: dict[str, str]) -> str:
    """The title of a law, with the region that made it."""
    return record["titulo"] + (f" {record.get('departamento') or ''}" if record.get("ambito") == "Autonómico" else "")


class Asked:
    """What the BOE was asked for one question: the laws that it told of, and each request that failed, with its reason."""

    def __init__(self, day: str = "") -> None:
        self.day = day or f"{date.today():%Y%m%d}"
        self.laws: dict[str, dict[str, str]] = {}
        self.failed: dict[str, str] = {}
        self.skipped: dict[str, str] = {}  # laws that stood among the first and cannot be the law of the day: number -> why

    def __call__(self, query: str, limit: int, what: str) -> list[dict[str, str]]:
        got = law.run(["boe", "search", "--raw", query, "--limit", str(limit)]) if query else Call()
        if got.code not in (EXIT_OK, EXIT_NOT_FOUND):
            self.failed[what] = got.error.partition("ERROR: ")[2] or got.error
            return []
        self.laws.update({r["id"]: r for r in got.records})
        return got.records

    def cannot(self, number: str) -> str:
        """Why this law was not in force on the day, as far as the list of laws tells: reading it would be for nothing."""
        r = self.laws.get(number, {})
        if (r.get("publicada") or "") > self.day:
            return f"published {_iso_date(r['publicada'])}"
        return "no longer in force" if r.get("vigencia_agotada") == "S" and self.day >= f"{date.today():%Y%m%d}" else ""

    def standing(self, order: list[Found], n: int) -> list[Found]:
        """The same list without the laws that cannot be the law of the day."""
        self.skipped |= {number: why for _, number, _ in order[:n] if (why := self.cannot(number))}
        return [x for x in order if not self.cannot(x[1])]


def rank_titles(found: list[dict[str, str]], title: str, words: str) -> list[Found]:
    """(score, number, title) of each law, the best first. The words of the question help a little: a title often has one of them."""
    wanted, also = set(stems(title)), set(stems(words))
    docs = [(r["id"], r["titulo"], set(stems(_about(r)))) for r in found]
    common = Counter(w for *_, has in docs for w in has)
    rare = lambda w: math.log(1 + LAWS_OF_SPAIN / (1 + common[w]))  # noqa: E731
    usual = sum(len(has) for *_, has in docs) / max(1, len(docs)) or 1
    out = [((sum(map(rare, wanted & has)) + 0.5 * sum(map(rare, (also - wanted) & has))) / (0.6 + 0.4 * len(has) / usual), number, name) for number, name, has in docs]
    return sorted((x for x in out if x[0] > 0), key=lambda x: (-x[0], x[1]))


def titles(asked: Asked, title: str) -> list[dict[str, str]]:
    """The laws of Spain whose titles have at least two of the words, or one when few have two."""
    found: dict[str, dict[str, str]] = {}
    for together in (2, 1):
        what = f'the titles with "{title}"'
        found.update({r["id"]: r for r in asked(title_query(title, together), MOST_TITLES, what)})
        if len(found) >= FEW or len(set(stems(title))) < 2 or what in asked.failed:
            break
    return list(found.values())


def by_turns(ranked: list[list[Found]]) -> list[Found]:
    """One list from that of each guess at the title: the best of each, then the second of each. The score is the share of the best one's."""
    rows = [[(score / some[0][0], number, name) for score, number, name in some] for some in ranked if some]
    out: dict[str, Found] = {}
    for n in range(max(map(len, rows), default=0)):
        for row in rows:
            if n < len(row):
                out.setdefault(row[n][1], row[n])
    return list(out.values())


def region_of(guesses: list[str]) -> str:
    """What finds the laws of the regions named in a guess at the title, after `departamento:`, or ""."""
    said = cited.plain(" ".join(guesses))
    return " OR departamento:".join(word for called, word in REGIONS.items() if re.search(rf"\b(?:{called})", said))


def _of_another(record: dict[str, str], region: str) -> bool:
    """A law of a region that no guess names, where one names a region."""
    made_by = cited.plain(record.get("departamento") or "")
    return bool(region) and record.get("ambito") == "Autonómico" and not any(word in made_by for word in region.split(" OR departamento:"))


def choose(asked: Asked, guesses: list[str], words: str, laws: int | None) -> tuple[list[Found], list[Found]]:
    """(the laws to read, others to name by title). Where a guess names a region, its laws are ranked among
    themselves: they are some 200, and one request lists them, so that a title which none of the guesses hits is there to be seen."""
    each, state = [], []
    for title in guesses:
        found = titles(asked, title)
        each.append(rank_titles(found, title, words))
        state.append(rank_titles([r for r in found if r.get("ambito") != "Autonómico"], title, words))
    if region := region_of(guesses):
        b = max(laws // 3, min(1, laws - 1)) if laws else READ_REGION[1]
        a = laws - b if laws else READ_REGION[0]
        found = asked(f"departamento:{region}", MOST_TITLES, "the laws of the region")
        own, rest = asked.standing(by_turns([rank_titles(found, title, words) for title in guesses]), a), asked.standing(by_turns(state), b)
        return own[:a] + rest[:b], own[a : a + OTHERS[0]] + rest[b : b + OTHERS[1]]
    n = laws or max(READ, 2 * len(each))
    ranked = asked.standing(by_turns(each), n)
    return ranked[:n], ranked[n : n + sum(OTHERS)]


_EVERYWHERE = _COMMON | frozenset("mismo misma cada todo toda todos todas otro otra otros otras parte plazo caso casos derecho interesado persona personas presente efectos".split())


def _forms(word: str) -> list[str]:
    """One and many: the search inside the texts takes a word as it is written."""
    if word.endswith("iones"):
        return [word, f"{word[:-5]}ión"]
    if word.endswith("ión"):
        return [word, f"{word[:-3]}iones"]
    if word.endswith("es") and len(word) > 5:
        return [word, word[:-2], word[:-1]]
    return [word, word[:-1]] if word.endswith("s") else [word, word + ("s" if word[-1] in "aeiouáéó" else "es")]


def by_text(asked: Asked, words: str, region: str = "") -> list[Found]:
    """The laws in whose text two of the words stand near each other, the best first. A pair that few laws have counts more."""
    telling: dict[str, str] = {}
    for w in re.findall(r"[a-záéíóúüñ]{4,}", words.lower()):
        if cited.plain(w) not in _EVERYWHERE:
            telling.setdefault(stem(cited.plain(w)), w)

    def ask(pair: tuple[str, str]) -> list[dict[str, str]]:
        near = " OR ".join(f'"{a} {b}"~{WINDOW}' for a in _forms(pair[0]) for b in _forms(pair[1]))
        return asked(f"texto:({near})", TOO_MANY, f'the texts with "{pair[0]}" near "{pair[1]}"')

    with ThreadPoolExecutor(3) as pool:
        answers = list(pool.map(with_ctx(ask), combinations(list(telling.values())[:TELLING], 2)))
    score: Counter[str] = Counter()
    for found in answers:
        if len(found) < TOO_MANY:
            for r in found:
                if not _of_another(r, region):
                    score[r["id"]] += math.log(LAWS_OF_SPAIN / len(found))
    return asked.standing([(points, number, asked.laws[number]["titulo"]) for number, points in sorted(score.items(), key=lambda x: (-x[1], x[0]))], READ_BY_TEXT)


def groups_in(given: list[str]) -> tuple[list[list[str]], list[str]]:
    """(the terms of each group, the terms that are not looked for): "tabaco crudo, acta" has two, of which the first stands in the text as it
    is written here. Single words make no group, and are looked for in another way when there is none."""
    groups, left = [], []
    for one in given:
        # a comma between two digits belongs to the number; a quotation mark would end the phrase
        cut = [" ".join(re.sub(r'["\\“”«»]', " ", t).split()).strip(" .()") for t in re.split(r"[;+]|(?<!\d),|,(?!\d)", one)]
        terms = list(dict.fromkeys(filter(None, cut)))
        good = [t for t in terms if any(w not in _EVERYWHERE for w in re.findall(r"\w+", cited.plain(t)))]
        if len(terms) < 2 and len(one.split()) != 2:  # one word, or a list of words without commas
            continue
        left += [t for t in terms if t not in good] + good[TERMS:]
        if good:
            groups.append(good[:TERMS])
    once: dict[frozenset[str], list[str]] = {}  # a group that is given twice tells no more than once
    for terms in groups:
        once.setdefault(frozenset(map(cited.plain, terms)), terms)
    groups = list(once.values())
    return groups[:GROUPS], left + [", ".join(terms) for terms in groups[GROUPS:]]


def by_groups(asked: Asked, groups: list[list[str]], region: str = "") -> tuple[dict[str, float], list[int]]:
    """(number of a law -> score, how many laws have each group). A group that few laws have counts more."""

    def ask(terms: list[str]) -> list[dict[str, str]]:
        said, what = "texto:(" + " AND ".join(f'"{t}"' for t in terms) + ")", f'the texts with "{", ".join(terms)}"'
        found = asked(said, GROUP_TELLS, what)
        if region and len(found) >= GROUP_TELLS:
            found = asked(f"(departamento:{region}) AND {said}", GROUP_TELLS, what)
        return [r for r in found if not _of_another(r, region)]

    with ThreadPoolExecutor(3) as pool:
        answers = list(pool.map(with_ctx(ask), groups))
    score: Counter[str] = Counter()
    for found in answers:
        if len(found) < GROUP_TELLS:
            for r in found:
                score[r["id"]] += math.log(LAWS_OF_SPAIN / len(found))
    return dict(score), list(map(len, answers))


def choose_by_groups(asked: Asked, groups: list[list[str]], guesses: list[str], laws: int | None) -> tuple[list[Found], list[Found], list[int]]:
    """(the laws to read, others to name by title, how many laws have each group), by the title and by the text together."""
    region, n = region_of(guesses), laws or READ_BY_GROUPS
    score, have = by_groups(asked, groups, region)
    found = {number: asked.laws[number] for number in score}
    found.update({r["id"]: r for r in asked(" OR ".join(filter(None, map(title_query, guesses))), MOST_TITLES, "the titles")})
    if region:
        found.update({r["id"]: r for r in asked(f"departamento:{region}", MOST_TITLES, "the laws of the region")})
    most = max(score.values(), default=1)
    by_title: dict[str, float] = {}
    total = {number: score.get(number, 0) / most for number in found}
    for some in [rank_titles(list(found.values()), title, "") for title in guesses]:
        for points, number, _ in some:
            by_title[number] = max(by_title.get(number, 0), points / some[0][0])
    for number, r in found.items():
        total[number] += TITLE_COUNTS * by_title.get(number, 0)
        if not region and r.get("ambito") == "Autonómico":  # who means the law of a region says so
            total[number] *= REGION_UNNAMED
    best = max(total.values(), default=1) or 1
    order = asked.standing([(total[n] / best, n, found[n]["titulo"]) for n in sorted(total, key=lambda n: (-total[n], n)) if total[n]], n)
    if n > 1 and not any(x[1] in score for x in order[:n]) and (hit := next((x for x in order if x[1] in score), None)):
        order.remove(hit)  # guesses at the title do not keep the best law out that the text finds
        order.insert(n - 1, hit)
    return order[:n], order[n : n + OTHERS_BY_GROUPS], have


def rank_articles(laws: list[audit.Law], words: str, day: str, weight: dict[str, float]) -> list[Hit]:
    """The articles in force on the day, by the words they share with the question (BM25; a heading counts twice)."""
    docs = []
    for act in laws:
        for name, wordings in act.articles.items() if not act.out_of_force(day) else ():
            key, _, called = name.partition("\t")
            then = audit._on(wordings, day)
            if not then or then[-1].gone or len(then[-1].lines) < 1 or key == "pr" or re.match(r"(?:cap[ií]tulo|t[ií]tulo|secci[oó]n|libro|subsecci[oó]n|\[?pre[aá]mbulo|pr\.?$|\[?firma)", called.strip("[ "), re.I):
                continue
            lines = then[-1].lines
            if audit._GONE.match(" ".join(lines[1:])) or len(lines) == 1 and re.search(r"[(\[](?:derogad|suprimid|anulad|sin contenido)[^()]{0,60}[)\]]?\W*$", lines[0], re.I):  # its heading stays printed
                continue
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
    words, (groups, left) = " ".join(a.words), groups_in(a.words)
    guesses = a.title or [words]
    try:
        day = date.fromisoformat(a.on).strftime("%Y%m%d") if a.on else f"{date.today():%Y%m%d}"
    except ValueError:
        die(f"--on {a.on!r}: write a real date as YYYY-MM-DD", EXIT_USAGE, tool=TOOL)
    if not stems(words):
        die("give words that the article itself would use, in the language of the law", EXIT_USAGE, tool=TOOL)
    named = [(number, act) for given in a.law or [] for number in kit._spelled(given)[:1] if (act := recognise(number))]
    if a.law and (len(named) < len(a.law) or any(act.source not in ("boe", "eu") for _, act in named)):
        die("--law takes the number of a Spanish or an EU law, such as BOE-A-1994-26003 or 32016R0679", EXIT_USAGE, tool=TOOL)
    out = Path(a.folder) / "sources"
    asked, others, told = Asked(day), [], []
    load = lambda number: audit._eu(number, a.lang, {"day": day}, out, law.run) if re.match(r"3\d{4}[A-Z]", number) else audit._spain(number, out, law.run)  # noqa: E731

    def read(numbers: list[str]) -> list[audit.Law]:
        with ThreadPoolExecutor(3) as pool:
            return list(pool.map(with_ctx(load), numbers))

    with run_cache():
        if named:
            kit._own_folder(out)
            laws, weight = read([act.id for _, act in named]), {}
        else:
            if not any(map(stems, guesses)):
                die("give words of the title of the law: --title \"arrendamientos urbanos\"", EXIT_USAGE, tool=TOOL)
            guesses = [g for g in guesses if stems(g)]
            if groups:
                chosen, others, have = choose_by_groups(asked, groups, guesses, a.laws)
                told = [(", ".join(terms), n) for terms, n in zip(groups, have)]
            else:
                chosen, others = choose(asked, guesses, words, a.laws)
                known = {x[1] for x in chosen}
                found = [] if a.laws else [(0.5, number, name) for _, number, name in by_text(asked, words, region_of(guesses)) if number not in known]
                chosen, known = chosen + found[:READ_BY_TEXT], {x[1] for x in others}
                others = [x for x in others if x not in found[:READ_BY_TEXT]] + [x for x in found[READ_BY_TEXT:] if x[1] not in known][:OTHERS_BY_TEXT]
            if not chosen:
                if asked.failed:
                    die(f"the BOE could not be asked, so this says nothing on whether there is such a law: {next(iter(asked.failed.values()))}", EXIT_UPSTREAM, tool=TOOL)
                late = f" and that was law on {_iso_date(day)} (not {'; '.join(f'{number}, {why}' for number, why in asked.skipped.items())})" if asked.skipped else ""
                looked = "has one of these groups of terms in its text, or words of a --title in its title. Try fewer or other terms, as the article itself would say them, and other titles" if groups else "has one of these words in its title. Try others with --title: the words of the title, not those of the facts"
                die(f"no law of Spain that the BOE keeps up to date{late} {looked}. EU law: `fazan search --eu WORDS`", EXIT_NOT_FOUND, tool=TOOL)
            kit._own_folder(out)
            laws = read([x[1] for x in chosen])
            if empty := sum(not act.unread and not act.in_force(day) for act in laws):  # the next ones take the place of the laws that had ended
                chosen, others = chosen + others[:empty], others[empty:]
                laws += read([x[1] for x in chosen[len(laws) :]])
            weight = {number: 0.5 + 0.5 * score for score, number, _ in chosen}
    hits = rank_articles(laws, " ".join([words, *(a.title or []), *(a.like or [])]), day, weight)[: a.limit]
    print("\n".join([*searched(asked, told, left), *report(hits, laws, others, day, a.folder)]))
    raise SystemExit(EXIT_OK if hits else EXIT_UPSTREAM if asked.failed or any(act.unread for act in laws) else EXIT_NOT_FOUND)


def searched(asked: Asked, told: list[tuple[str, int]], left: list[str]) -> list[str]:
    """What the search for the laws came to: how many have each group, what was not looked for, and what failed."""
    out = [f"INCOMPLETE: the BOE did not answer for {what}: {why[:200]}. The right law can be missing: run this again" for what, why in asked.failed.items()]
    if told:
        out.append("Laws with each group of terms: " + "; ".join(f'"{said}" ' + ("?" if f'the texts with "{said}"' in asked.failed else f"{GROUP_TELLS} or more, too many to help" if n >= GROUP_TELLS else str(n)) for said, n in told))
        if left:
            out.append(f"Not looked for in the texts: {'; '.join(left)}. At most {GROUPS} groups of {TERMS} terms, and no word that every law has")
    if asked.skipped:
        out.append("Not read, as they were not the law that day: " + "; ".join(f"{number} ({why})" for number, why in asked.skipped.items()))
    return out


def report(hits: list[Hit], laws: list[audit.Law], others: list[Found], day: str, folder: str) -> list[str]:
    title = lambda text: text if len(text) < 150 else f"{text[:60]} ... {text[-80:]}"  # noqa: E731
    out = [f"Laws read as they stood on {_iso_date(day)}:"]
    for act in laws:
        why = f"NOT READ: {act.unread[:200]}" if act.unread else audit.iso(act.out_of_force(day)) or ("NOTHING IN FORCE THAT DAY" if not act.in_force(day) else audit.iso(act.perhaps_over(day))[:300])
        out.append(f"  {act.id}  {title(act.title)}" + (f"  {why}" if why else ""))
    if hits:
        out += ["", "Their articles that share most words with yours, the best first. A list to choose from, no answer:"]
        for n, h in enumerate(hits, 1):
            out += [f"{n}. {h.act} {h.key}  {h.name} ({h.since}" + (f"; {h.wordings} wordings" if h.wordings > 1 else "") + ")", f"   \"{h.said}\""]
        out += ["", f"Read the right one with its rules on time before you answer: fazan compare {hits[0].act} {hits[0].key} day={_iso_date(day)}"]
    else:
        out += ["", "No article in force that day has these words."]
    if others:
        # A title without its day, "Ley 1/2014, de 19 de marzo, Agraria de Castilla y León", says as much in half the room.
        short = lambda name: re.sub(r"(?<=\d{4}), de \d{1,2} de \w+(?= ?,)", "", name).rstrip(".")[:120]  # noqa: E731
        out += ["Not the right law? Others with your words in the title or the text, not read:", *(f"  {number} {short(name)}" for _, number, name in others), "Read one with --law NUMBER, or guess again: --title can be given several times, each with other words."]
    return out
