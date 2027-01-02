"""fazan - one command for a legal question about a dated case.

  1. fazan new my-case purchase=2026-08-20 delivery=2026-08-24   a folder that remembers the dates of the case
  2. cd my-case
  3. fazan search Defensa de los Consumidores                    the number of a law (--eu: EU law, --in uk: UK law)
  4. fazan compare BOE-A-2007-20555 102                          the law on each of those dates, with the link to cite it by
  5. fazan deadline --from 2026-08-24 --days 14 --regime eu      count a deadline instead of doing it in your head
  6. write answer.md: every quotation beside its link
  7. fazan check                                                 blocks wrong words, wrong dates and untold gaps
  8. fazan review                                                second-reader brief; then `fazan check --require-review`
  9. fazan recheck                                               later: has anything changed?

One question without a case: `fazan compare BOE-A-2007-20555 102 purchase=2026-08-20` needs no folder.

Once after installing: `fazan setup` links the skills for your coding agents, `fazan doctor` checks dependencies, network access, and optional keys.

The single tools work here too: `fazan law --help`, and so on for sources, coi, stats, archive, pdf-extract, evidence.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date
from difflib import SequenceMatcher
import hashlib
import importlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import shlex
import sys
import tomllib
from typing import Any
from urllib.parse import unquote

from fazan import run_cli
from fazan.args import Parser
from fazan.act import COUNTRIES, EU_IN_BOE, EU_NUMBER, PLACES, REGIONS, STATES, recognise

EXIT_OK = 0
EXIT_BLOCKED = 1
EXIT_USAGE = 2
EXIT_NOT_FOUND = 3
EXIT_UPSTREAM = 4

TOOL = "fazan"
CASE = "case.toml"
COMPARISONS = "compared"  # the folder with one file for each comparison
COMPARED = "compared.txt"  # only the list of them: a search for words here must not find an old comparison and take it for the new one
MODULES = {"law": "law", "sources": "sources", "coi": "coi", "stats": "stats", "archive": "archive", "pdf-extract": "pdf_extract", "evidence": "evidence"}


def die(msg: str, code: int = EXIT_USAGE, *, tool: str = TOOL) -> None:
    print(f"[{tool}] ERROR: {msg}", file=sys.stderr)
    raise SystemExit(code)


def _iso_date(day: str) -> str:
    return f"{day[:4]}-{day[4:6]}-{day[6:8]}" if len(day) == 8 and day.isdigit() else day


def _today8() -> str:
    return date.today().strftime("%Y%m%d")


MAX_WORDS = 6000  # characters of one wording on the screen; the file always holds all of it
ROOM = 14000  # and for all the laws of a question: one long article alone is shown whole, as the rule that decides can stand in its last paragraph
SCREEN = 28000  # characters of a whole comparison: agents are shown about 30,000 of a command that worked
SCREEN_FAILED = 9000  # and about 10,000 of one that failed
MAX_RULES = 6  # sentences shown of one rule
MAX_SENTENCE = 1000  # characters of one of them where it will be quoted from the screen
_DECIDES = re.compile(
    r"\b(?:(?:that|this|those|such) dates?|shall (?:continue to )?apply|remain applicable|entry into force|repealed"
    r"|(?:esa|dicha|esta|la) fecha|en vigor|entrada en vigor|se (?:regir|aplicar|tramitar)[aá]n?|ser[aá]n? (?:de aplicaci[oó]n|aplicables?)|derogad[oa]s?"
    r"|(?:cette|ladite) date|entrée en vigueur|s'appliquent?|(?:reste|demeure)(?:nt)? applicables?|abrogée?s?)\b", re.I
)
_PLAIN_RESULT = {  # the same for a question without a case: no `fazan check` follows, so nothing has to be closed or linked
    "same": "SAME WORDING on every date, and no rule found that starts between them",
    "choose": "DEPENDS ON THE DATE: the words differ, or a rule below says from when or to which cases they apply",
    "rule": "SAME WORDING, BUT A RULE BELOW NAMES A LATER DAY: read from when or to which cases it applies",
    "incomplete": "NOT COMPLETE: read what is marked CHECK or MISSING below",
}
_RESULT = {
    "same": "SAME WORDING on every date, and no rule found that starts between them. This does not say that the rule applied",
    "choose": "DEPENDS ON THE DATE: decide which date governs, and quote the rule that says so with #rule",
    "rule": "SAME WORDING, BUT A RULE BELOW NAMES A LATER DAY: decide which date governs, and quote the rule that says so with #rule",
    "incomplete": "NOT KNOWN: something could not be read. Close the open points first",
}


# ---------------- the case ----------------


def read_case(folder: Path) -> tuple[dict[str, str], bool]:
    """(the dates of the case, whether it is a general question without any)."""
    file = folder / CASE
    if not file.is_file():
        die(f"no {CASE} in {folder.resolve()}: go to the folder of the case, or make one with `fazan new my-case purchase=2026-08-20`", EXIT_USAGE, tool=TOOL)
    try:
        case = tomllib.loads(file.read_text(encoding="utf-8"))
        found, general = case.get("events", {}), case.get("general", False)
        if not isinstance(found, dict) or not isinstance(general, bool):
            raise ValueError("`events` must be a table and `general` true or false")
    except (OSError, ValueError) as exc:
        die(f"cannot read {file}: {exc}. A date looks like this: purchase = 2026-08-20", EXIT_USAGE, tool=TOOL)
    if general == bool(found):
        die(f"{file} needs either dates under [events] or `general = true`, not {'both' if found else 'neither'}", EXIT_USAGE, tool=TOOL)
    from fazan.applicable import parse_events

    return parse_events([f"{name}={day}" for name, day in found.items()]), general


def _ask_dates() -> list[str]:
    print("Which dated things happened in this case? For example: order, delivery, complaint, reply.")
    found: list[str] = []
    while name := input("What happened (Enter when done): ").strip():
        found.append(f"{re.sub(r'\s+', '-', name)}={input('  On which day (YYYY-MM-DD): ').strip()}")
    return found


def cmd_new(a: argparse.Namespace) -> None:
    folder = Path(a.folder)
    if (folder / CASE).exists():
        die(f"{folder / CASE} exists: add or correct the dates in that file", EXIT_USAGE, tool=TOOL)
    if a.general and a.dates:
        die("give dates or --general, not both", EXIT_USAGE, tool=TOOL)
    dates = a.dates or ([] if a.general or not sys.stdin.isatty() else _ask_dates())
    if not dates and not a.general:
        die(f"which dates matter? For example `fazan new {a.folder} ordered=2026-08-20 delivered=2026-08-24`, or --general for a question without a case", EXIT_USAGE, tool=TOOL)
    for given in dates:
        try:
            date.fromisoformat(given.partition("=")[2])
        except ValueError:
            die(f"{given!r}: write a name, = and a real date as YYYY-MM-DD, such as delivered=2026-08-24", EXIT_USAGE, tool=TOOL)
    from fazan.applicable import parse_events

    events = parse_events(dates)
    (folder / "sources").mkdir(parents=True, exist_ok=True)
    lines = ["general = true  # a question about today's law, without dates of a case"] if a.general else [
        "# Every dated fact of the case. After a change, run `fazan compare` again.", "[events]", *(f'"{name}" = {_iso_date(day)}' for name, day in events.items())
    ]
    (folder / CASE).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Made {folder}/ with {CASE}.")
    # A case is private wherever it lies. A folder that is itself a repository, or has its own rules, is left as it is.
    if (folder / ".git").exists() or (folder / ".gitignore").exists():
        print("LOOK AT THIS: this folder has its own git settings. Make sure that git does not publish your case")
    else:
        (folder / ".gitignore").write_text("*\n", encoding="utf-8")
    print("Next: " + (f"cd {folder}, " if folder != Path(".") else "") + "find your law with `fazan search WORDS` (add `--eu` or `--in COUNTRY`), then " + ("`fazan law <source> text ID --article N` (for Spain: `fazan law boe text ID --article N`)" if a.general else "`fazan compare ID ARTICLE`"))


# ---------------- search and compare ----------------


_KIND_WORDS = {"ley", "real", "decreto", "orden", "para", "sobre", "como", "desde", "entre", "según"}
_REGION_COUNTRIES = {"at": "Austria", "au": "Australia", "ca": "Canada", "ch": "Switzerland", "de": "Germany"}


def _places_table() -> str:
    import textwrap

    def columns(items: list[tuple[str, str]], width: int = 24) -> list[str]:
        rows = [f"{code:<6} {name}" for code, name in items]
        cols = 3
        per = (len(rows) + cols - 1) // cols
        out = []
        for i in range(per):
            cells = [rows[j] for j in range(i, len(rows), per)]
            out.append("  " + "".join(f"{c:<{width}}" for c in cells[:-1]) + cells[-1])
        return out

    countries = sorted((c.code, c.name) for c in COUNTRIES.values())
    states = sorted((s.code, s.name) for s in STATES.values())
    by_group: dict[str, list[tuple[str, str]]] = {}
    for r in REGIONS.values():
        by_group.setdefault(r.code.partition("-")[0], []).append((r.code, r.name))
    region_lines = []
    for pfx in sorted(by_group):
        entries = sorted(by_group[pfx])
        label = _REGION_COUNTRIES.get(pfx, pfx.upper())
        listed = ", ".join(f"{code} ({name})" for code, name in entries)
        region_lines += textwrap.wrap(f"{label} ({len(entries)}): {listed}", 100, initial_indent="  ", subsequent_indent="    ", break_on_hyphens=False)

    return "\n".join([
        f"Countries ({len(countries)}, plus Spain by default and EU with --eu):",
        *columns(countries),
        "",
        f"US states ({len(states)}):",
        *columns(states, width=29),
        "",
        f"Regions ({len(REGIONS)}):",
        *region_lines,
        "",
        "For any other jurisdiction: fazan sources find COUNTRY",
    ])


def _country(said: str) -> str:
    """The code of a country, US state, or region given by its code or name (or `list` to print them all)."""
    low = said.strip().lower()
    if low in ("es", "spain", "españa", "espana"):
        return ""  # what a search without --in reads
    if low == "list":
        print(_places_table())
        raise SystemExit(EXIT_OK)
    code = next((c.code for c in PLACES.values() if low in (c.code, c.name.lower())), "")
    if not code:
        from fazan.sources import place_code

        code = place_code(said)  # Holland, NRW, Zurich
    if not code:
        import difflib

        names = {c.code: c.code for c in PLACES.values()} | {c.name.lower(): c.code for c in PLACES.values()}
        near = difflib.get_close_matches(low, list(names), 1, cutoff=0.75)
        hint = f" Did you mean '{names[near[0]]}' ({PLACES[names[near[0]]].name})?" if near else ""
        raise argparse.ArgumentTypeError(
            f"{said!r} is not a known country, US state, or region code here.{hint} "
            f"Run `fazan search --in list` to see all {len(PLACES)} codes, or `fazan sources find {said}` for any other jurisdiction."
        )
    return code


def _find(a: argparse.Namespace, query: str, *options: str) -> Any:
    from fazan import law

    source = "eu" if a.eu else a.country or "boe"
    return law.run([source, "search", query, *(["--acts"] if source == "eu" else ["--limit", "200"] if not options else []), *options])


def _near(a: argparse.Namespace, words: list[str]) -> Any:
    """The laws whose title has most of the words, when none has them all; None when there are none of these either."""
    if a.eu or a.country:
        for left in reversed([w for w in words if len(w) > 3][:6]):
            run = _find(a, " ".join(w for w in words if w != left))
            if run.records:
                print(f"No title has all these words. Without {left!r}:", file=sys.stderr)
                return run
        return None
    asked = [w for w in words if re.fullmatch(r"\w{4,}", w) and w.lower() not in _KIND_WORDS]
    if len(asked) < 2:
        return None
    from fazan.sources import _norm

    run = _find(a, " or ".join(f"titulo:{w}" for w in asked), "--raw", "--limit", "2000")
    has = lambda r: sum(bool(re.search(rf"\b{_norm(w)}", _norm(r["titulo"]))) for w in asked)  # noqa: E731
    most = max(map(has, run.records), default=0)
    if not most:
        return None
    print(f"No title has all these words. These have {most} of {', '.join(asked)}:", file=sys.stderr)
    run.records = [r for r in run.records if has(r) == most]
    return run


def cmd_search(a: argparse.Namespace) -> None:
    words = " ".join(a.words).split()
    run = _find(a, " ".join(words))
    if run.code == EXIT_NOT_FOUND and len(words) > 1:
        run = _near(a, words) or run
    rows = run.records
    if not a.eu and not a.country:  # the laws themselves before the many that only change them
        rows = sorted(rows, key=lambda r: (r.get("vigencia_agotada") == "S", bool(re.search(r"\b(?:modifica|reforma|correcci[oó]n|deroga|convalida)", r["titulo"], re.I)), len(r["titulo"])))
    for r in rows[:20]:
        print(f"{r.get('id') or r['celex']}  {r.get('titulo') or r['title']}" + ("  [NO LONGER IN FORCE]" if r.get("vigencia_agotada") == "S" or r.get("in_force") is False else ""))
    for line in run.said:
        print(line, file=sys.stderr)
    if run.code not in (EXIT_OK, EXIT_NOT_FOUND):
        print("The search did not work, so this does not say whether such a law exists.", file=sys.stderr)
    elif not rows:
        print("Try fewer words, or words of the official title" + ("." if a.eu else f" in {PLACES[a.country].language}." if a.country else " in Spanish. This searches the law of Spain only: add `--eu` for EU law, `--in COUNTRY` for other countries, US states, and regions (`fazan search --in list` shows all codes), or `fazan sources find COUNTRY` for any other jurisdiction."), file=sys.stderr)
    raise SystemExit(run.code or (EXIT_OK if rows else EXIT_NOT_FOUND))


def _own_dates(words: list[str]) -> tuple[list[str], list[str]]:
    """(the laws and articles, the dates given among them): `compare BOE-A-2009-1 29 order=2025-12-02`, or a bare 2025-12-02, whose name is the day itself.

    Who writes today=2026-12-22 on another day means that day: it is one more date, and the real today is compared as always."""
    dated = [w for w in words if not recognise(w) and re.match(r"[\w-]+=|\d{4}-\d\d-\d\d$", w)]
    for given in dated:
        try:
            date.fromisoformat(given.rpartition("=")[2])
        except ValueError:
            die(f"{given!r}: write a name, = and a real date as YYYY-MM-DD, such as delivered=2026-08-24", EXIT_USAGE, tool=TOOL)
    plain = [w.removeprefix("today=") for w in dated]
    return [w for w in words if w not in dated], list(dict.fromkeys(w if "=" in w else f"{w}={w}" for w in plain))


def _named_day(name: str, day: str) -> str:
    return _iso_date(day) if name == _iso_date(day) else f"{name} {_iso_date(day)}"


_KIND_OF_EU = {"reg": "R", "dir": "L", "dec": "D"}


def _spelled(word: str) -> list[str]:
    """A law as people also write it, in the form `recognise` knows, and the article it names: boe:BOE-A-1995-25444#a248, nl/BWBR0005290,
    celex:32016R0679, and addresses of the BOE and of EUR-Lex. Any other word comes back as it is."""
    plain = unquote(word.strip())
    if eli := re.search(r"\beli/(reg|dir|dec)(?:_\w+)?/(\d{4})/(\d{1,4})\b", plain):
        return [f"3{eli[2]}{_KIND_OF_EU[eli[1]]}{int(eli[3]):04d}"]
    if re.match(r"https?://(?:[\w-]+\.)*(?:boe\.es|europa\.eu)/", plain):
        plain = (re.search(r"BOE-[A-Z]-\d{4}-\d+(?:#[\w-]+)?|(?<=CELEX:)\w+(?:\(\d+\))?", plain) or [word])[0]
    for start in (r"(?:boe|es)[:/] ?(?=BOE-)", r"(?:celex|eu)[:/ ] ?(?=\d{5}[A-Z])", r"(?:uk|gb)[:/](?=[a-z]+/\d)", r"nl[:/](?=BWBR)"):
        plain = re.sub(rf"^{start}", "", plain, flags=re.I)
    plain = re.sub(r"^0(\d{4}[A-Z]\d{4})(?:-\d{8})?$", lambda m: f"3{m[1].upper()}", plain, flags=re.I)  # a consolidated text: its act is what is compared on each date
    number, mark, article = plain.partition("#") if plain[:4].upper() == "BOE-" else (plain, "", "")
    return [number, article] if mark and article and recognise(number) else [plain if recognise(plain) else word]


def _requests(words: list[str]) -> list[tuple[str, str | None]]:
    """(act, article) for each comparison asked for: BOE-A-2007-20555 102 103 32019L0771 15."""
    from fazan._law import ORDINAL

    asked: list[tuple[str, list[str]]] = []
    for word in [w for given in words for w in _spelled(given)]:
        if named := recognise(word):
            if "applicable" not in named.commands:
                die(f"{word} can be read with `fazan law {named.source} text`, but not compared: give the number of the act as it was published, such as 32019L0771", EXIT_USAGE, tool=TOOL)
            asked.append((named.id + named.provision, []))
        elif EU_IN_BOE.fullmatch(word):  # also behind another law, where it would be taken for an article
            die(f"{word} {EU_NUMBER}", EXIT_USAGE, tool=TOOL)
        elif not asked and (cited := re.fullmatch(r"(?:\((?:EU|UE|EC|CE|EEC|CEE)\) ?)?(?:No\.? ?)?(\d{1,4})/(\d{1,4})(?:/(?:EU|UE|EC|CE|EEC|CEE))?", word, re.I)):
            year, number = sorted(map(int, cited.groups()), key=lambda n: not 1952 <= n <= date.today().year)
            eu = f"An EU act is 3{year}R{number:04d} as a regulation, 3{year}L{number:04d} as a directive. " if 1952 <= year and number < 10000 else ""
            die(f"{word!r} does not say whose law it is. {eu}A Spanish one: `fazan search Ley {word}` gives its number; another country: `fazan search --in COUNTRY WORDS`", EXIT_USAGE, tool=TOOL)
        elif not asked:
            die(
                f"{word!r} is not the number of a law Fazan recognises. Examples: BOE-A-2007-20555 (Spain), "
                "32019L0771 (EU), ukpga/2015/15 (UK), de/bgb (Germany), us-ny/RPP (New York), ca-on/06r17 (Ontario). "
                "Find the right number with `fazan search WORDS` (add `--eu` or `--in COUNTRY`; `fazan search --in list` shows all codes). "
                "For other countries: `fazan sources find COUNTRY`",
                EXIT_USAGE,
                tool=TOOL,
            )
        elif asked[-1][1] and re.fullmatch(ORDINAL, word, re.I) and asked[-1][1][-1][-1].isdigit():  # `60 ter` without quotation marks
            asked[-1][1][-1] += f" {word}"
        else:
            asked[-1][1].extend(re.sub(rf"(?<=\d)\.(?={ORDINAL}$)", " ", part.strip(), flags=re.I) for part in word.split(",") if part.strip())  # 31.bis
    return list(dict.fromkeys((act, article) for act, articles in asked for article in articles or [None]))


def _shown(text: str, file: str, first_line: int, room: int = MAX_WORDS) -> str:
    if len(text) <= room:
        return text
    return f"{text[:room].rsplit('\n', 1)[0]}\n[... CUT HERE: read the rest in {file} from line {first_line}]"


def _changes(old: str, when: str, new: str) -> str:
    """A later wording without the lines that stayed the same, so that the change can be seen. Two prints of one law can differ
    in their quotation marks and dashes, which is no change, as for `fazan check`."""
    from fazan.quotes import flat

    before, after = old.splitlines(), new.splitlines()
    out: list[str] = []
    for op, a, b, c, d in SequenceMatcher(None, [flat(x) for x in before], [flat(x) for x in after], autojunk=False).get_opcodes():
        if op == "equal" and sum(map(len, after[c:d])) > 200:
            out.append(f"[{d - c} line{'s' * (d - c > 1)} as on {when}]")
        else:
            out += after[c:d]
        if op == "delete":
            out += [f"[no longer there: {line}]" for line in before[a:b]]
    return "\n".join(out)


_LAW_NUMBER = re.compile(r"\b(\d{1,4}/(?:19|20)\d\d)\b")


def _on_another_law(text: str, title: str, amending: str) -> bool:
    """Whether a Spanish transitional rule names laws by number, and the one compared is not among them. title: of the law compared, which
    has its number. A rule that names no law at all can be about this one. The number of the amending act itself does not count."""
    named = set(_LAW_NUMBER.findall(text))
    own = _LAW_NUMBER.search(title)
    return bool(named) and bool(own) and own[1] not in named and not re.search(rf"\b{re.escape(amending)}\b", text)


def _aside(p: Any, text: str, record: dict[str, Any], title: str = "") -> bool:
    """Whether a rule is only named: one of the law's own that started before the case and gives no later date, or a final
    or additional provision of an amending act that neither sets a start nor names the law compared, or a transitional one on other laws."""
    from fazan.applicable import rule_dates
    from fazan.stored import jurisdiction

    first = min(record["events"].values())
    if p.act == record["id"]:
        return record["id"] not in (record.get("recent") or []) and "" < p.begins <= first and not any(d > first for d in rule_dates(text, jurisdiction(record)))
    year, number = re.fullmatch(r"BOE-[A-Z]-(\d{4})-(\d+)", record["id"]).groups() if record["id"].startswith("BOE") else ("", "")
    if year and re.match(r"### \S+ — Disposici[oó]n transitoria", p.heading):  # a decree that changes thirty laws has rules on old cases for each of them
        return _on_another_law(text, title, p.act)
    if not re.match(r"### \S+ — Disposici[oó]n (?:final|adicional)", p.heading):
        return False
    return not re.search(rf"entrar[áa]n? en vigor|^.{{,120}}vigencia|\b\d+/{year}\b|BOE-[A-Z]-{year}-{number}\b", text)


_START = re.compile(r"\bentrar[áa]n? en vigor|\b(?:surt|produc)\w+ (?:sus )?efectos\b", re.I)
_EU_START = re.compile(r"\bThis (?:Regulation|Directive|Decision)\b[^.;]{0,120}\b(?:shall apply from|shall enter into force)|\bMember States shall (?:adopt|bring into force|apply)\b[^.;]{0,160}\blaws, regulations|\bLos Estados miembros (?:adoptarán|pondrán)\b[^.;]{0,160}\bdisposiciones legales|\bLes États membres (?:adoptent|mettent)\b[^.;]{0,160}\bdispositions législatives|\b(?:El presente|La presente|Le présent|La présente) [^.;]{0,160}(?:aplica|en vigor|en vigueur|applicable)", re.I)
_EU_ON_TIME = re.compile(r"\b(?:transitional|transitori\w+|transitoires?|entry into force|entrada en vigor|entrée en vigueur|application in time|date of application|repeal\w*|derogaci\w+|abrogation|already placed|existing)\b", re.I)
# Words on cases from before or after a day: "proceedings instituted on or after", "placed on the market before". Such an article can have no title at all.
_EU_CASES = re.compile(r"\b(?:before|prior to|until|after|antes del?|hasta|después del?|con posterioridad a|avant|jusqu'au|après|postérieurement)\s+(?:el |le |la |du |au )?(?:día )?\d{1,2}(?:er|\.)? \w+ \d{4}|\b(?:continue to|siguen|seguirá\w*|continue\w* (?:à|de)) |\b(?:only|únicamente|uniquement) to\b", re.I)
_EU_BODY = re.compile(r"\b(?:Commission|ESMA|EBA|EIOPA|ESRB|ENISA|AMLA|ECHA|EFSA|EMA|ACER|ECB|EDPB|(?:European )?Board|Agency|AI Office)\b[^.;]{0,160}\bshall\b(?! apply)")


def _eu_order(p: Any, lines: list[str], record: dict[str, Any]) -> int:
    """Which rule of an EU act is read first: 0 for the one on the start of the act, 1 for one on old cases or on the article compared, 2 for a date that
    only another article has. An act such as the one on batteries has a date in every third article, and the one that decides stood last."""
    text = " ".join(lines[p.start + 1 : p.end])
    title = " ".join(lines[p.start + 1 : p.start + 3])
    article = record.get("article")
    year, number = re.fullmatch(r"\d(\d{4})[A-Z]{1,2}0*(\d+).*", record["id"]).groups()
    if p.act == record["id"]:
        own = bool(article) and bool(re.search(rf" Article {re.escape(str(article))}\b", p.heading) or _names(text, str(article)))
    else:  # an act that changes many: only its words on this one
        own = bool(re.search(rf"\b(?:{year}/{number}|{number}/{year}|{number}/{year[2:]})\b", text))
    return 0 if _EU_START.search(text) else 1 if own or _EU_ON_TIME.search(title) or _EU_CASES.search(text) else 2


def _names(text: str, article: str) -> bool:
    """Whether a UK rule names the provision compared: "a notice under section 21", "sections 7 to 9A"."""
    kind, _, number = article.rpartition(" ")
    return bool(re.search(rf"\b{kind.split()[-1] if kind else ''}s? (?:\w+(?:\(\w+\))*(?:,| and| to| or) )*{number}\b", text, re.I))


def _item_of(sentences: list[str], n: int) -> bool:
    """Whether this is a dated item of a list whose opening words decide: "Chapter III shall apply from: (i) 2 December 2027 as regards ..."."""
    from fazan._law import LIMIT, dates_in

    if not re.match(r"(?:▼\w+ )?\(?\w{1,4}\)|[-–—•]", sentences[n]) or not dates_in(sentences[n]):
        return False
    opening = next((s for s in reversed(sentences[:n]) if not re.match(r"(?:▼\w+ )?\((?:[ivx]+|\d+)\)|[-–—•]", s)), "")
    return opening.endswith(":") and bool(LIMIT.search(opening) or _DECIDES.search(opening) or re.search(r"\bapply from:$", opening))


def _rules(record: dict[str, Any], lines: list[str], parts: tuple[Any, ...], told: dict[str, str], plain: bool) -> list[str]:
    """The sentences of the rules that tell cases apart by date. `told`: text -> name of the rules that another article has shown.
    plain: whole sentences that can be quoted from the screen, and the rules about something else by name only."""
    from fazan import passages, uk
    from fazan._law import LIMIT
    from fazan.applicable import REPORTING
    from fazan.stored import jurisdiction

    file = record["path"]
    out, aside, undated, known = [], [], [], 0
    courts = next((n for n, line in enumerate(lines) if line.startswith(passages.COURTS)), len(lines))
    # With the same words on every date, only the acts that wrote them shortly before the case can matter.
    shown = set(record["recent"]) if record["decision"] == "same" else {p.act for p in parts}
    european = jurisdiction(record) == "eu"
    rules = [p for p in parts if p.rule and p.act in shown - {""} and p.start < courts]
    wordings = Counter((p.act, p.provision) for p in rules if p.provision)
    for p in sorted(rules, key=lambda p: _eu_order(p, lines, record)) if european else rules:
        text = " ".join(" ".join(line for line in lines[p.start + 1 : p.end] if not passages.is_note(line)).split())
        if not text or passages.NO_RULES in text:
            continue
        name = re.sub(r"^\S+ — ", f"{p.act}, ", p.heading.removeprefix("### ").partition(" [")[0]) or p.act
        if wordings[p.act, p.provision] > 1:  # one rule in two wordings, and only its heading says which of them is the later one
            name += passages.plain_marks(p.heading)
        if text in told:
            if told[text] == name:
                known += 1
            else:  # a decree that parliament did not keep is often passed again with the same rules
                (out if any(f": {told[text]}" in line.partition("\n")[0] for line in out) else aside).append(f"  line {p.start + 1}: {name}: the same words as {told[text]}")
            continue
        told[text] = name
        since = f" [in force since {_iso_date(p.begins)}]" if plain and p.begins and "[" not in name else ""
        sentences = re.split(r"(?<=[.;:])\s+", text)
        deciding = [s for n, s in enumerate(sentences) if (LIMIT.search(s) or _DECIDES.search(s) or _item_of(sentences, n)) and not REPORTING.search(s)]
        if len(deciding) > 1:  # the title of the provision says nothing beside its sentence
            deciding = [s for s in deciding if not re.fullmatch(r"(?:Entrada en vigor|Entry into force|Entrée en vigueur)\.?", s, re.I)]
        if european:  # a day by which an EU body has to report or write a standard says nothing on which law governs a case
            deciding = [s for s in deciding if not _EU_BODY.search(s)]
        if plain and p.act != record["id"] and len(starting := [s for s in deciding if _START.search(s)]) and re.match(r"### \S+ — Disposici[oó]n final", p.heading):
            deciding = starting  # what else stands there is about the other laws that the act changes
        british = uk.split_reference(record["id"])
        if british and _names(text, record["article"]):
            deciding = deciding or [text]
        elif jurisdiction(record) not in ("es", "eu", "uk"):  # in a language or a form in which no program here tells the deciding sentences apart
            deciding = re.split(r"(?<=[.;:])(?<!\b\w\.)(?<!\b\d\d\.)(?<!BGBl\.)(?<!\bSb\.)(?<!\bčl\.)(?<!\bodst\.)(?<!\bpísm\.)(?<!\bods\.)(?<!\bZb\.)\s+(?!aasta\b|gada\b|pant|punkt|apakšpunkt|daļ|pielikum)(?=[^\W\d_])|(?<=。)(?![）」』]|[^（）]*）)\s*(?=.)", text)  # not after the day of "17. März", the "a." of a list, the year of "2022. aasta" or "2022. gada", the number of "155. panta" "262/2006 Sb." or "§ 5 ods. 2"; Japanese has no space after its full stop
        if european and _eu_order(p, lines, record) == 2:
            if deciding:
                aside.append(f"  line {p.start + 1}: {name}: \"{deciding[0][:150]}{'...' if len(deciding[0]) > 150 else ''}\"" + (f" and {len(deciding) - 1} more" if len(deciding) > 1 else ""))
            else:
                undated.append(f"{re.sub(r'^\S+ (?=Article )', '', name) if p.act == record['id'] else name} (line {p.start + 1})")
            continue
        if not deciding or british and not (LIMIT.search(text) or _names(text, record["article"])) or not british and _aside(p, text, record, lines[0]):
            aside.append(f"  line {p.start + 1}: {name}: {text[:110]}")
            continue
        most = 2 * MAX_RULES if european and _eu_order(p, lines, record) == 0 else MAX_RULES  # the start of an act can be a list with a day for each chapter
        size = MAX_SENTENCE if plain else 400
        out.append(f"  line {p.start + 1}: {name}{since}" + "".join(f"\n    \"{s[:size]}{'...' if len(s) > size else ''}\"" for s in deciding[:most]) + (f"\n    and {len(deciding) - most} more sentences there" if len(deciding) > most else ""))
    if plain and (out or aside or undated or known):
        others: dict[str, list[str]] = {}
        for line in aside:
            at, act, provision = re.match(r"  line (\d+): (\S+?),? (.+?)(?:: |$)", line).groups()
            subject = re.sub(r"^.*?Disposici[oó]n transitoria \w+\. ", "", line.partition(": ")[2])[:60] if act != record["id"] and "transitoria" in provision else ""
            others.setdefault(act, []).append(f"{provision.partition(' [')[0]} {at}" + (f" ({subject}...)" if subject else ""))
        return [
            f"RULES on which date counts. Whole sentences of the law, unless they end in '...': the rest stands in {file} at the line named",
            *(out or ["  none that fits these dates"]),
            *([f"Older rules, or about something else, by line of that file: {'; '.join(f'{act}: {', '.join(named)}' for act, named in others.items())}"] if others else []),
            *([f"Nothing on time was recognised in: {', '.join(undated)}"] if undated else []),
            *([f"  and the {known} rules already shown above for this law"] if known else []),
        ]
    return [
        f"RULES on which law applies. These are extracts: read the one that fits your case in {file}, and quote its deciding sentence with [rule]({file}#rule)",
        *out,
        *(["Other rules, which look older than the case or about something else. Look here when none above decides:", *aside] if aside else []),
        *([f"No sentence on the start of this act or on older cases was recognised in: {', '.join(undated)}"] if undated else []),
        *([f"  and the {known} rules already shown above for this law"] if known else []),
    ] if out or aside or undated or known else []


def describe(folder: Path, record: dict[str, Any], told: dict[str, str], plain: bool = False, room: int = MAX_WORDS) -> str:
    """A comparison as a person or an agent needs it: the words on each date, how to cite them, and what is still open. plain: without a case,
    so without the links and the open points that `fazan check` wants."""
    from fazan import passages
    from fazan.applicable import gap_id
    from fazan.eu_articles import tidy
    from fazan.stored import jurisdiction

    file = record["path"]
    body = (folder / file).read_text(encoding="utf-8")  # with our header, so that the line numbers are those of the file
    lines, parts = body.splitlines(), passages.read(body)
    doubts = record.get("doubts") or []
    names: dict[str, list[str]] = {}  # two things can have happened on one day, or one of them today
    for name, day in {**record["events"], "today": record["today"]}.items():
        names.setdefault(day, []).append(name)
    article = "the act" if not record.get("article") else str(record["article"]) if jurisdiction(record) in PLACES else f"Article {record['article']}"
    title = lines[0].removeprefix("# Which law applied: ").removesuffix(f", {record.get('article')}").removesuffix(f", {article}")
    # Somebody who reads that the words differ looks for a difference. Where only a rule is later, say so.
    result = "rule" if record["decision"] == "choose" and record.get("differs") is False and set(record["act_status"].values()) == {"in_force"} else record["decision"]
    out = [f"=== {record['id']}, {article}" + (f": {title[:160]}" if title != record["id"] else ""), (_PLAIN_RESULT if plain else _RESULT)[result] if result != "same" or not doubts else "SAME WORDING IN THE OFFICIAL TEXT, BUT DO NOT RELY ON IT"]
    out += [f"DOUBT: {doubt}" for doubt in doubts]
    listed = [re.match(r"\d+ additional or final provisions of (\S+) hold a date .*?: (`.*)", note) for note in (record.get("notes") or []) if plain]
    out += [f"Note: {note}" for note in record.get("notes") or [] if not plain or " additional or final provisions of " not in note]
    printed: dict[str, str] = {}
    last: dict[str, tuple[str, str]] = {}
    wordings: list[tuple[Any, tuple[str, ...]]] = []
    for p in (p for p in parts if p.heading and not p.rule):
        wordings.append((p, p.days or (wordings[-1][1] if wordings else ())))  # one date can have several provisions
    for p, days in wordings:
        called = [(name, d) for d in dict.fromkeys(days) for name in names.get(d, [d])]
        when = ", ".join(_named_day(name, d) for name, d in called)
        words = "\n".join(line for line in lines[p.start + 1 : p.end] if line.strip() and not passages.is_note(line))
        if jurisdiction(record) == "eu":
            words = tidy(words)
        told_words = f"The same words as on {printed[words]}." if words in printed else _changes(*last[p.provision], words) if p.provision in last else words
        out += ["", f"--- {when}{passages.plain_marks(p.heading)}", _shown(told_words, file, p.start + 1, room)]
        if any(mark.startswith("no effective date") or mark.endswith("see BOE's note on it") for mark in p.marks):  # the day stands only in the words of BOE's editors
            out += [f"BOE's note on it: {note.removeprefix(passages.BOE_NOTE)[:500]}" for note in p.notes if re.search(r"efectos (?:de|desde)", note, re.I)][:2]
        if p.begins and sum(q.provision == p.provision and d == days for q, d in wordings) > 1:  # two wordings for one day
            when += f", in the wording of {_iso_date(p.begins)}"
        last[p.provision] = (words, when)
        printed.setdefault(words, when)
        out += [f"COURT RULING, tell it: {note}" for note in dict.fromkeys(p.court_notes.values())]
        if plain:
            continue
        out.append(f"Cite: [{article}]({file}#{called[0][0]})" + (f"  or {' '.join('#' + name for name, _ in called[1:])}" if called[1:] else ""))
    if record.get("rules_found") and (record["decision"] != "same" or record.get("recent")):
        out += ["", *_rules(record, lines, parts, told, plain)]
    if any(listed):
        out.append(f"Other provisions with a date, which do not name {article}: {'; '.join(f'{m[1]} {', '.join(re.findall(r'`(.+?)`', m[2]))}' for m in listed if m)} (`fazan law boe text ACT --article NAME` prints one)")
    for gap in record.get("gaps") or []:
        cases = [note.removeprefix(passages.BOE_NOTE) for p in parts if gap_id(gap) in p.heading for note in p.notes]
        others = _on_other_articles(cases, record.get("article"))
        listed = [f"  * {case[:260]}" for case in cases if case not in others]
        if others:
            at = next(n for n, line in enumerate(lines, 1) if line.startswith("### ") and gap_id(gap) in line)
            listed.append(f"  * {len(others)} more name only other articles. They are listed in {file} from line {at}")
        if plain:
            at = next((n for n, line in enumerate(body.splitlines(), 1) if line.startswith("### ") and gap_id(gap) in line), 0)
            if listed or not others:
                two = re.search(r"BOE's dates are uncertain on (.+); see the heading", gap)
                out.append(
                    f"NOT LOOKED INTO: {len(listed)} court cases on this act that BOE ties to no article ({file} from line {at}). They matter only where somebody disputes that it is valid" if listed
                    else f"TWO WORDINGS on {two[1]}: what is marked CHECK above says which part of each was the law then" if two and any("had effect already" in p.heading or "has effect only" in p.heading for p in parts)
                    else f"MISSING: {gap}")
            continue
        told_as = f"BOE ties these court cases to no article. See whether one concerns {article}" if listed else gap
        out += [f"OPEN POINT {gap_id(gap)}: {told_as}", *listed, f"  Close it, or say in your answer what you did not look into, with this link: [open point]({file}#{gap_id(gap)})"]
    return "\n".join(out)


def _on_other_articles(cases: list[str], article: str | None) -> list[str]:
    """The court cases whose words name articles, and not the one compared. One that names a range, a chapter or no article at all can concern it, and stays."""
    from fazan.boe_applicable import _naming

    if not re.match(r"\d|Disposici", article or ""):
        return []
    here = _naming(article)
    wide = re.compile(r"\d\S* (?:a|al|hasta) (?:el |la )?\d|siguientes|\bss\b|t[ií]tulo|cap[ií]tulo|secci[oó]n|libro|anexo|disposici|totalidad|en su conjunto", re.I)
    said = {case: case.partition(": ")[2] for case in cases}
    return [case for case, words in said.items() if re.search(r"\barts?\.? ?\d|\bart[ií]culos? \d", words, re.I) and not wide.search(words) and not here(words)]


_LIST = "This is only a list, the newest first. The words of the law are in the files it names."


def _own_folder(place: Path) -> None:
    """Make a folder for files that hold the dates of a case. Outside a case folder nothing else keeps git from publishing them; a folder that was there is left as it is."""
    if not place.exists():
        place.mkdir(parents=True)
        (place / ".gitignore").write_text("*\n", encoding="utf-8")


def _save_comparison(folder: Path, asked: list[tuple[str, str | None]], events: dict[str, str], lang: str, table: list[str], text: list[str]) -> tuple[Path, list[str]]:
    """(the file of this comparison, its lines). Its name shows the acts, articles and dates, so that no comparison takes the place of another one: also not when
    the same one finds something else, as after a site did not answer. The table stands behind the first line."""
    from fazan._http import safe_filename

    acts: dict[str, list[str]] = {}
    for act, article in asked:
        acts.setdefault(act, []).append(article or "whole")
    named = [f"{act}_{'-'.join(articles)}" for act, articles in acts.items()]
    days = sorted(set(events.values()))
    request = hashlib.sha256(json.dumps([asked, sorted(events.items()), lang if any(re.match(r"[234]\d{4}[A-Z]", act) for act in acts) else ""]).encode()).hexdigest()[:6]
    name = f"{safe_filename('_'.join(named[:2]) + (f'_and_{len(named) - 2}_more' if len(named) > 2 else ''), 80)}_{'_'.join(map(_iso_date, days[:2]))}{f'_to_{_iso_date(days[-1])}' if len(days) > 2 else ''}_{request}"
    place = folder / COMPARISONS
    place.mkdir(exist_ok=True)
    for turn in range(1, 1000):
        file = place / f"{name}{f'_{turn}' if turn > 1 else ''}.txt"
        first = f"Comparison of {date.today().isoformat()}, in {file.as_posix()}. Dates: {', '.join(_named_day(n, d) for n, d in events.items())}, today. Compared: {'; '.join(f'{act} {', '.join(articles)}' if articles != ['whole'] else act for act, articles in acts.items())}"
        lines = [first, *table, "", *text]
        whole = "\n".join(lines) + "\n"
        try:
            with file.open("x", encoding="utf-8") as fh:
                fh.write(whole)
            break
        except FileExistsError:
            if file.read_text(encoding="utf-8") == whole:  # the same comparison with the same result, on the same day
                os.utime(file)
                break
    if (folder / CASE).is_file():
        _list_comparisons(folder, events)
    return file, lines


def _list_comparisons(folder: Path, events: dict[str, str]) -> None:
    listed = folder / COMPARED
    if listed.is_file() and not listed.read_text(encoding="utf-8").startswith(_LIST):  # from a version that kept the last comparison here
        os.replace(listed, folder / COMPARISONS / "from_an_older_version.txt")
    dates = f" Dates: {', '.join(_named_day(n, d) for n, d in events.items())}, today. "
    lines = [_LIST]
    for file in sorted((folder / COMPARISONS).glob("*.txt"), key=lambda f: (f.stat().st_mtime_ns, f.name), reverse=True):
        with file.open(encoding="utf-8") as fh:
            first = fh.readline().rstrip()
        lines.append(first + ("" if dates in first else f"  [IN {file.name}, WITH OTHER DATES THAN {CASE} HAS NOW: compare again]"))
    tmp = listed.with_name(f".{COMPARED}.{os.getpid()}.tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, listed)


def cmd_compare(a: argparse.Namespace) -> None:
    folder = Path(a.case)
    what, given = _own_dates(a.what)
    if given and (folder / CASE).is_file():
        die(f"this is the folder of a case, and {CASE} holds its dates: add {' and '.join(given)} there, so that `fazan check` knows it, and compare without it", EXIT_USAGE, tool=TOOL)
    undated = not given and not (folder / CASE).is_file()
    if not what:
        die("compare which law? Name it with its articles, such as `fazan compare BOE-A-2007-20555 102 delivered=2026-08-24`", EXIT_USAGE, tool=TOOL)
    asked = _requests(what)  # a wrong law leaves no folder behind
    if undated:
        given = [f"{date.today().isoformat()}={date.today().isoformat()}"]
        print(f"No date was given, so this is the law of today only. For another day add it: `fazan compare {' '.join(a.what)} delivered=2026-08-24`")
    if given:
        from fazan.applicable import parse_events

        events, general = parse_events(given), False
        for name in ("sources", COMPARISONS):
            _own_folder(folder / name)
    else:
        events, general = read_case(folder)
    if general:
        die(f"this is a general question without case dates, so there is nothing to compare. Fetch today's text with `fazan law <source> text ID --article N` (e.g. `fazan law boe text ...`, `fazan law eu text ... --as-of {date.today().isoformat()}`, or `fazan law uk text ...`).", EXIT_USAGE, tool=TOOL)
    dates = [part for name, day in events.items() for part in ("--event", f"{name}={_iso_date(day)}")]

    from fazan import _http, article as article_names, contents, law
    from fazan.applicable import gap_id

    def one(request: tuple[str, str | None]) -> tuple[dict[str, Any] | None, list[str], int]:
        """(the record, or None when it failed; what else has to be told, the reason of a failure first; exit code)"""
        act, article = request
        kind = recognise(act).source
        run = law.run([kind, "applicable", act, *(["--article", article] if article else []), *dates, *(["--lang", a.lang] if kind == "eu" else [])], out=folder / "sources")
        listing = lambda: contents.of(act, kind, {**events, "today": date.today().strftime("%Y%m%d")} if not undated else events, a.lang, folder, " ".join(map(shlex.quote, given)) if given and not undated else "")  # noqa: E731
        if run.code == EXIT_USAGE and not article and kind == "boe":  # no provision says when the act starts
            told = listing()
            if any(line.startswith(contents.WHOLE) for line in told):
                return None, ["NO ARTICLE WAS NAMED, so nothing was compared", "", *told], EXIT_OK
        if run.code:
            near = article_names.nearest(kind, act, article, run, law.run)
            return None, [run.error, *(line for line in run.said if line != run.error), *near], run.code
        record = {**run.records[-1]}
        record["path"] = f"sources/{Path(record['path']).name}"
        if not article and (kind == "eu" or kind == "boe" and record.get("article")):  # the act alone: the reader looks for the article. An act that BOE did not consolidate is compared whole
            record["contents"] = listing()
        # Its open points are in the comparison already, and a wait for a site is over.
        return record, [line for line in run.said if re.match(r"\[\w+\] (?:WARNING|ERROR): ", line) and not any(f"{gap_id(gap)}: {gap}" in line for gap in record["gaps"])], EXIT_OK

    with _http.run_cache():
        pool = ThreadPoolExecutor(4)
        running = [pool.submit(_http.with_ctx(one), request) for request in asked]
        late = wait(running, timeout=a.wait).not_done
        pool.shutdown(wait=not late, cancel_futures=True)
        slow = f"its site had not answered after {a.wait:g} seconds, so this says nothing about the law. The others are complete: ask for this one alone again, and add `--wait 300` if it stays slow"
        done = [(None, [slow], EXIT_UPSTREAM) if f in late else f.result() for f in running]
    worst = next((code for *_, code in done if code), EXIT_OK)
    # Failures first, then what needs a decision, then equal wordings. Each part is written for a reader of those above it.
    order = sorted(range(len(asked)), key=lambda n: 0 if not (r := done[n][0]) else 2 if r["decision"] == "same" and not r.get("doubts") else 1)
    listed, told = set(), {}
    table: list[str] = []
    parts: list[list[str]] = []
    for n in order:
        record, said, code = done[n]
        shown = [describe(folder, record, told, bool(given), max(MAX_WORDS, ROOM // len(asked))), *(f"LOOK AT THIS: {line}" for line in said)] if record else [f"=== {' '.join(filter(None, asked[n]))}", f"FAILED: {said[0]}" if code else said[0], *said[1:]]
        if record and record.get("contents"):  # above the rules on time, which can fill the screen
            head, _, rest = shown[0].partition("\n\n")
            shown[0] = "\n".join([head, "", *record["contents"], "", rest])
        lines = [line for line in "\n".join(shown).splitlines() if line not in listed]  # the rulings on a law, and what went wrong with it, are the same for each of its articles
        listed.update(line for line in lines if line.startswith(("  * ", "LOOK AT THIS: ")))
        result = lines[1].partition(":")[0].partition(" on every date")[0] if record else lines[1]
        table.append(" ".join(filter(None, asked[n])) + f": {result}" + (f"; open points: {len(record['gaps'])}" if record and record.get("gaps") else "") + f"; line {len(asked) + 3 + sum(map(len, parts))}")
        parts.append([*lines, ""])
    # The whole goes to a file too: what does not fit on the screen can be read there, at the line given in the table.
    table = table if len(asked) > 1 else []
    whole, lines = _save_comparison(folder, asked, events, a.lang, table, [line for part in parts for line in part])
    left = (SCREEN_FAILED if worst else SCREEN) - 300  # for the last line
    if given:  # a model that changes folders between two commands looked for these files on the whole disk
        print(f"Files of this comparison are in {folder.resolve()}")
    for at, line in enumerate(lines, 1):
        left -= len(line) + 1
        if left < 0 and at > len(table) + 2:
            print(f"NOT SHOWN, the screen is full: read the rest in {whole} from line {at} of {len(lines)}")
            break
        print(line)
    else:
        if given and not worst and not any(line.startswith(("MISSING: ", "LOOK AT THIS: ", "DOUBT: ", "NO ARTICLE WAS NAMED")) for line in lines):
            print("COMPLETE: every law, date and rule on time asked for was read, and nothing failed. The sentences above can be quoted as they stand")
    if late:
        _leave(worst)
    raise SystemExit(worst)


def _leave(code: int) -> None:
    """End at once. A normal end would wait for the requests that are still running."""
    sys.stdout.flush()
    os._exit(code)


# ---------------- check and recheck ----------------


def cmd_check(a: argparse.Namespace) -> None:
    from fazan import evidence, review

    answer = Path(a.answer)
    events, general = read_case(answer.parent)
    if not answer.is_file():
        die(f"{answer} does not exist: write the answer there, each quotation beside its link", EXIT_NOT_FOUND, tool=TOOL)
    answer_bytes = answer.read_bytes()
    report = evidence.verify(answer, events, general=general)
    if hashlib.sha256(answer_bytes).hexdigest() != report["answer_sha256"]:
        die(f"{answer} changed while checking: run `fazan check` again", EXIT_BLOCKED, tool=TOOL)

    problems = list(report["problems"])
    warnings = list(report["warnings"])
    rpath = Path(a.review_file) if getattr(a, "review_file", None) else (answer.parent / review.REVIEW_FILE)
    ctx_sha = review.context_digest(answer.parent, report["dependencies"])
    rev = review.validate_review(answer, rpath, answer_bytes=answer_bytes, answer_sha=report["answer_sha256"], context_sha=ctx_sha)
    require_review = bool(getattr(a, "require_review", False))
    if require_review and not rev["ok"]:
        for p in rev["problems"]:
            problems.append({"where": rpath.name, "problem": p})
    elif rev["present"] and not rev["ok"]:
        warnings.extend(rev["problems"])
    elif not rev["present"] and review.HIGH_STAKES_RE.search(answer_bytes.decode("utf-8", errors="replace")):
        warnings.append("this answer touches a high-stakes topic (deadline, court, appeal, penalty, housing, or claim) with no review.md: run `fazan review`, have a fresh session write review.md, then run `fazan check --require-review`")

    # Confirm answer.md was not edited mid-check, then persist the combined result atomically.
    if hashlib.sha256(answer.read_bytes()).hexdigest() != report["answer_sha256"]:
        die(f"{answer} changed while checking: run `fazan check` again", EXIT_BLOCKED, tool=TOOL)
    report["problems"] = problems
    report["warnings"] = list(dict.fromkeys(warnings))
    report["result"] = "blocked" if problems else "passed"
    report["review"] = {
        "required": require_review,
        "present": rev["present"],
        "ok": rev["ok"],
        "review_file": Path(os.path.relpath(rpath, answer.parent)).as_posix(),
        "review_sha256": rev.get("review_sha256", ""),
        "summary": rev.get("summary", ""),
        "findings": rev.get("findings", 0),
    }
    evidence.save_report(answer, events, general=general, report=report)

    passed, counted = not problems, report["counted"]
    if not passed:
        print(f"BLOCKED: {len(problems)} to correct in {answer}")
    elif counted["quotations"]:
        print(f"QUOTATIONS MATCH: {counted['quotations']} in {answer}, through {counted['links']} links")
    else:
        print(f"NO QUOTATIONS in {answer}, so no words were compared")
    print("Law checked for: " + (f"{'today' if report['law_of'] in (None, _today8()) else _iso_date(report['law_of']) + ', when the oldest text was downloaded'} (general question)" if general else ", ".join(f"{n} {_iso_date(d)}" for n, d in events.items())))
    for file in report["dates_not_checked"]:
        print(f"DATES NOT CHECKED: {file} is the law of another country. Only its words were compared, and they may not be the law on your dates, or may be repealed: read its notes, and the version of each date if the site has it")
    print("Support for the conclusions: NOT CHECKED BY PROGRAM. Read each quotation against the sentence it appears in.")
    if rev["present"] and rev["ok"]:
        disclosed = f"; {rev['findings']} finding(s) disclosed" if rev["findings"] else "; 0 findings"
        print(f"Second reader: {rpath.name} on file ({rev['summary']}{disclosed}; matches {answer.name} {rev['answer_sha256'][:12]})")
    for number, p in enumerate(problems, 1):
        print(f"{number}. {p['where']}: {p['problem']}")
    for warning in report["warnings"]:
        print(f"LOOK AT THIS: {warning}")
    if bare := report["without_a_quotation"]:
        print(f"{len(bare)} sentences without a quotation. No program checked them:", *(f"  - {text}" for text in bare), sep="\n")
    raise SystemExit(EXIT_OK if passed else EXIT_BLOCKED)


def cmd_quotes(a: argparse.Namespace) -> None:
    from fazan import quoted

    folder = Path(a.sources)
    if a.law:
        from fazan import _http, history, law

        acts = [number for given in a.law for number in _spelled(given)[:1]]
        if len(acts) < len(a.law) or any((act := recognise(number)) is None or act.source != "boe" for number in acts):
            die("--law takes the number of a Spanish law, such as BOE-A-1994-26003: only the BOE gives every wording that a law ever had. For another law, give `fazan audit` the text and the days that count", EXIT_USAGE, tool=TOOL)
        if not (wanted := quoted.asked(a.what)):
            die("give the words themselves, each sentence in quotation marks, or a file that holds quotations", EXIT_USAGE, tool=TOOL)
        _own_folder(folder)
        with _http.run_cache():
            lines, code = history.report(wanted, list(dict.fromkeys(acts)), folder, law.run)
        print("\n".join(lines))
        raise SystemExit(code)
    if not (folder / "manifest.jsonl").is_file():
        die(f"{folder} holds no saved texts: run `fazan compare` or `fazan law ... text` here first, or name their folder with --sources", EXIT_NOT_FOUND, tool=TOOL)
    lines, missing = quoted.report(a.what, folder)
    print("\n".join(lines))
    raise SystemExit(EXIT_BLOCKED if missing else EXIT_OK)


def cmd_audit(a: argparse.Namespace) -> None:
    from fazan import audit, cited, law
    from fazan.applicable import parse_events

    rest, given = _own_dates(a.what)
    if len(rest) != 1:
        die("give one file to check, and the dates of the case: `fazan audit letter.md signed=2019-02-10`", EXIT_USAGE, tool=TOOL)
    try:
        known = cited.known_names(a.act or [])
    except ValueError as problem:
        die(str(problem), EXIT_USAGE, tool=TOOL)
    days = {**(parse_events(given) if given else {}), "today": f"{date.today():%Y%m%d}"}
    text = audit.draft(rest[0])
    folder = Path(a.folder)
    _own_folder(folder / "sources")
    found = audit.audit(text, days, folder, law.run, known)
    if a.json:
        print(json.dumps([vars(f) for f in found], ensure_ascii=False, indent=1))
    else:
        print("\n".join(audit.report(found, days, folder)))
    raise SystemExit(EXIT_BLOCKED if any(f.kind == "wrong" for f in found) else EXIT_OK)


def cmd_recheck(a: argparse.Namespace) -> None:
    answer = Path(a.answer)
    events, general = read_case(answer.parent)
    try:
        report = json.loads(answer.with_suffix(".check.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        report = {}  # evidence says what to do
    if report and (report.get("events"), report.get("general")) != ({} if general else events, general):
        die("the dates in case.toml changed after the last check: run `fazan compare` again for each law, then `fazan check`", EXIT_BLOCKED, tool=TOOL)
    from fazan import _http, recheck

    run = _http.call_command(["evidence", "recheck", answer.name], lambda: recheck.cmd_recheck(argparse.Namespace(target=str(answer))))
    for row in run.records:
        more = "; ".join(re.sub(r"`fazan evidence verify [^`]*`", "`fazan check`", str(x)) for x in [*(row.get("changes") or []), row.get("why")] if x)
        print(f"{row['state'].replace('_', ' ').upper()}: {row['file']}" + (f": {more}" if more else ""))
    for line in run.said:
        print(re.sub(r"`fazan evidence verify [^`]*`", "`fazan check`", line), file=sys.stderr)
    raise SystemExit(run.code)


def _cmd_setup(a: argparse.Namespace) -> None:
    from fazan import doctor

    doctor.cmd_setup(a)


def _cmd_doctor(a: argparse.Namespace) -> None:
    from fazan import doctor

    doctor.cmd_doctor(a)


def _cmd_deadline(a: argparse.Namespace) -> None:
    from fazan import deadline

    deadline.cmd_deadline(a)


def _cmd_find(a: argparse.Namespace) -> None:
    from fazan import find

    find.cmd_find(a)


def _cmd_mcp(_: argparse.Namespace) -> None:
    from fazan import mcp

    mcp.serve()


def _cmd_watch(a: argparse.Namespace) -> None:
    from fazan import watch

    watch.cmd_watch(a)


def _cmd_review(a: argparse.Namespace) -> None:
    from fazan import review

    review.cmd_review(a)


def _main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] in MODULES:
        sys.argv = sys.argv[1:]  # the record of a saved file names the tool that made it
        return importlib.import_module(f"fazan.{MODULES[sys.argv[0]]}").main()
    from fazan.deadline import REGIMES

    ap = Parser(prog=TOOL, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="{new,search,find,compare,audit,watch,quotes,deadline,check,review,recheck,mcp,setup,doctor}")
    ap.add_argument("--version", action="version", version=f"fazan {version('fazan')}")
    p = sub.add_parser("new", help="Make the folder of a case, with its dates")
    p.add_argument("folder", help="folder to create for the case, e.g. studies/my-case")
    p.add_argument("dates", nargs="*", metavar="name=YYYY-MM-DD", help="every dated fact, such as delivered=2026-08-24; asked for when left out")
    p.add_argument("--general", action="store_true", help="a question about today's law, without a case")
    p.set_defaults(fn=cmd_new)
    p = sub.add_parser("search", help="Find the number of a law by words of its title: Spain, the EU with --eu, or another country with --in")
    p.add_argument("words", nargs="+")
    which = p.add_mutually_exclusive_group()
    which.add_argument("--eu", action="store_true")
    which.add_argument("--in", dest="country", type=_country, metavar="COUNTRY", help="country, US state, or region code or name (e.g. uk, de, us-ny, ca-on); without it, the law of Spain. Run `fazan search --in list` to see all codes.")
    which.add_argument("--uk", dest="country", action="store_const", const="uk", help="the same as --in uk")
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("find", help="Find the article that decides, as it stood on a day, when you do not know the law: looks for Spanish laws by rare terms of their text and by words of their title, reads the best, and ranks their articles")
    p.add_argument("words", nargs="+", help="3 to 5 groups of two or three rare terms that stand together in the article itself, in the language of the law, each group in quotation marks with commas between its terms: \"tabaco crudo, acta\" \"primas, intermediarios\". Single words without commas work too, and find less: they are looked for in pairs. Not the facts, no names, and no words that stand in every law, such as plazo")
    p.add_argument("--title", action="append", metavar="WORDS", help="2 to 5 words of the title of the law, such as \"prevención de riesgos laborales construcción\". Give it two or three times, each with another guess: the narrow subject, the wider field, and the region where there is one")
    p.add_argument("--like", action="append", metavar="SENTENCE", help="the sentence that decides, as you imagine it in the law: its words count when the articles are ranked. It finds no law. Can be given twice")
    p.add_argument("--on", metavar="YYYY-MM-DD", help="the day that counts (default: today). The words of another day are not looked at")
    p.add_argument("--law", action="append", metavar="NUMBER", help="search only in this law of Spain or the EU. Can be given several times")
    p.add_argument("--laws", type=int, metavar="N", help="how many of the laws that it finds are read (default 6; without groups 5, or two for each guess at the title, and 3 found by their text). Laws named with --law are all read")
    p.add_argument("--limit", type=int, default=10, metavar="N", help="how many articles are shown (default 10)")
    p.add_argument("--lang", default="ENG", choices=["ENG", "SPA", "FRA", "DEU", "ITA"], help="language of an EU law given with --law (default ENG)")
    p.add_argument("--folder", default=".", help="where ./sources is made for the texts (default: here)")
    p.set_defaults(fn=_cmd_find)
    p = sub.add_parser("compare", help="The wording of articles on every date, the rules that decide between them, and what is still open. Needs no case folder when the dates are in the command")
    p.add_argument("what", nargs="+", metavar="LAW ARTICLE NAME=DATE", help='one law or several, each followed by its articles (none: only its rules on time), and the dates: BOE-A-2007-20555 102 "66 ter" 32019L0771 15 16 ordered=2026-08-20. Name them all in one call: it saves requests. In the folder of a case, leave out the dates')
    p.add_argument("--lang", default="ENG", choices=["ENG", "SPA", "FRA"], help="for EU law (default ENG)")
    p.add_argument("--case", default=".", help="folder of the case, or the one to save to (default: this one)")
    p.add_argument("--wait", type=float, default=60, metavar="SECONDS", help="how long to wait for a slow site before the finished laws are shown without it (default 60)")
    p.set_defaults(fn=cmd_compare)
    p = sub.add_parser("watch", help="Which laws of a list changed since a day, or will change")
    p.add_argument("what", nargs="+", metavar="REGISTER|LAW ARTICLE", help='a text file with one rule on each line, as people write it ("Código Civil, art. 1902", "GDPR, Article 30(5)") or by number ("BOE-A-1994-26003 9"; # starts a comment; - reads the standard input); or the rules themselves, as for compare')
    p.add_argument("--since", metavar="YYYY-MM-DD", help="compare today with this day (default: one year back)")
    p.add_argument("--json", action="store_true", help="print one JSON object for programs")
    p.add_argument("--sources", default="sources", help="folder for the texts (default: ./sources)")
    p.add_argument("--wait", type=float, default=240, metavar="SECONDS", help="how long to wait for a slow site before the others are shown without it (default 240)")
    p.set_defaults(fn=_cmd_watch)
    p = sub.add_parser("deadline", help="Count a legal deadline by program and save a citable calculation record")
    end = p.add_mutually_exclusive_group(required=True)
    end.add_argument("--from", dest="frm", metavar="YYYY-MM-DD", help="start date (notification, delivery, act)")
    end.add_argument("--before", metavar="YYYY-MM-DD", help="count back from this day, such as a hearing")
    p.add_argument("--days", type=int, help="number of days")
    p.add_argument("--months", type=int, help="number of months")
    p.add_argument("--years", type=int, help="number of years")
    p.add_argument("--regime", required=True, choices=list(REGIMES), help="legal counting regime")
    p.add_argument("--holidays", action="append", metavar="YYYY-MM-DD,...", help="public holidays to skip (comma-separated or repeated)")
    p.add_argument("--start-inclusive", action="store_true", help="days only: include the start date as day 1 instead of starting the next day")
    p.add_argument("--calendar-days", action="store_true", help="es-admin + days: count calendar days (rolling off non-working end per Law 39/2015 art. 30.5)")
    p.add_argument("--working-days", action="store_true", help="eu + days: count working days instead of calendar days")
    p.add_argument("--include-august", action="store_true", help="es-court: count August (e.g. dismissals, labour, urgent/fundamental rights)")
    p.add_argument("--include-christmas", action="store_true", help="es-court: count 24 Dec-6 Jan (e.g. dismissals, urgent matters)")
    p.add_argument("--pause-august-months", action="store_true", help="es-court + months: pause month counting during August (LJCA art. 128.2)")
    p.add_argument("--full-days", action="store_true", help="with --before: clear days")
    p.add_argument("--if-day-off", choices=["earlier", "later", "stay"], help="with --before, when the law is silent")
    p.add_argument("--note", help="short single-line note on why this start date and regime apply")
    p.add_argument("--case", default=None, help="case folder containing case.toml (default: current directory if case.toml exists)")
    p.add_argument("--out", help="override output directory for the calculation record")
    p.set_defaults(fn=_cmd_deadline)
    p = sub.add_parser("quotes", help="Compare quotations with the texts saved here, without a case: where each stands and since when it is the law, or what the law says in its place")
    p.add_argument("what", nargs="+", metavar="QUOTATION|FILE", help="each quotation in quotation marks, or a file that holds them: a draft, or JSON with fields such as `quote`; - reads the standard input")
    p.add_argument("--sources", default="sources", help="folder of the saved texts (default: ./sources)")
    p.add_argument("--law", action="append", metavar="NUMBER", help="look in every wording that this Spanish law ever had: since when the words are the law, until when they were, which act changed them, and what the article says today. One call for many sentences. Can be given several times")
    p.set_defaults(fn=cmd_quotes)
    p = sub.add_parser("audit", help="Check every citation of law and judgments in a letter, a brief or an answer of a model: wrong, to compare, not checked, exact. Needs no case folder and no links")
    p.add_argument("what", nargs="+", metavar="FILE [NAME=YYYY-MM-DD]", help="the text (.md, .txt, .docx, .pdf, or - for the standard input), and the days of the case that count, such as signed=2019-02-10: each citation is read on all of them and today")
    p.add_argument("--act", action="append", metavar="NAME=NUMBER", help="which law a name in the text means, when it is not recognised: --act \"the Housing Act=ukpga/1988/50\". Can be given several times")
    p.add_argument("--folder", default=".", help="where ./sources is made for the texts (default: here)")
    p.add_argument("--json", action="store_true", help="the findings for a program")
    p.set_defaults(fn=cmd_audit)

    p = sub.add_parser("check", help="Check answer.md against the saved sources and the dates of the case; exit 1 if blocked")
    p.add_argument("answer", nargs="?", default="answer.md")
    p.add_argument("--require-review", action="store_true", help="also require a valid, up-to-date review.md matching answer.md")
    p.add_argument("--review-file", help="path to review file (default: review.md beside answer.md)")
    p.set_defaults(fn=cmd_check)
    p = sub.add_parser("review", help="Print a ready-to-run second-reader brief for answer.md, or validate review.md with --check")
    p.add_argument("answer", nargs="?", default="answer.md")
    p.add_argument("--check", action="store_true", help="validate review.md against the current answer.md; exit 1 if missing, stale, or incomplete")
    p.add_argument("--review-file", help="path to review file (default: review.md beside answer.md)")
    p.set_defaults(fn=_cmd_review)
    p = sub.add_parser("recheck", help="Download the sources of a checked answer again and say what changed")
    p.add_argument("answer", nargs="?", default="answer.md")
    p.set_defaults(fn=cmd_recheck)
    p = sub.add_parser("mcp", help="Serve the tools check_citations, law_on_dates, what_changed and find_law to an app without a command line, such as Claude Desktop (Model Context Protocol, standard input and output)")
    p.set_defaults(fn=_cmd_mcp)
    p = sub.add_parser("setup", help="Link Fazan's skills for your coding agents (~/.agents/skills and ~/.claude/skills)")
    p.add_argument("--remove", action="store_true", help="remove the installed skill links and unedited copies")
    p.set_defaults(fn=_cmd_setup)
    p = sub.add_parser("doctor", help="Check dependencies, network access, skills, and optional keys; exit 1 if anything required is missing")
    p.add_argument("--json", action="store_true", help="print checks as JSON")
    p.add_argument("--keys", action="store_true", help="tell for each source that needs a key of your own how to get it")
    p.set_defaults(fn=_cmd_doctor)
    a = ap.parse_args()
    a.fn(a)


def main() -> None:
    run_cli(_main)


if __name__ == "__main__":
    main()
