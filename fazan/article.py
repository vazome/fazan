"""What `fazan law ... text ACT --article N` shows at once: the words of each provision, the notes on it, where the rules on time of the
act stand, and the receipt of the saved file. For every place, because all of them save their files in the same form.

An agent that reads one article can miss what changes it. So nothing is cut without a line that begins with NOT SHOWN, headings with
their marks are always printed, and the names of the transitional, final and amending provisions come with every answer. These names,
and the close ones when a provision was not found, are read from pages that this command has fetched already. Only in the UK it asks for one page more, the contents of the act."""
from __future__ import annotations

from dataclasses import dataclass
import difflib
import json
from pathlib import Path
import re
import sys
import tempfile
from typing import Any, Callable, Iterable

import fazan
from fazan import _http, _law, eu_articles, passages, receipt
from fazan._http import EXIT_INTERNAL, EXIT_NOT_FOUND, EXIT_OK, EXIT_UPSTREAM, EXIT_USAGE, Call, die

ALONE = 12000  # characters of one provision on the screen, when at most two are asked for
EACH = 6000  # of each when there are more, as `compare` shows
SCREEN = 28000  # of all together: agents are shown about 30,000 of a command
NOTES = 3000  # of the notes on one provision
MAX_NAMED = 12  # provisions with rules on time in one line
TOOL = "law"

_EU = ("eu", "cellar", "eurlex")

Run = Callable[..., Call]

# Titles of provisions that say when an act applies or which older act it changes, in the languages of the acts that are read here.
# Not the words alone: "Übergang", "overgang", "geçiş" and "revogação" are also the transfer of a risk, a right of way and the end of a contract.
_PASSING = re.compile(
    r"transitional|transitory|transition|transitori|transitoire|\bsavings?\b(?! (?:for|bank|account|scheme|plan))|übergangs(?:vorschrift|bestimmung|regel|recht|frist)|überleitung|overgangs|övergångs|przejściow|p[rř]echodn"
    r"|siirtymäs|üleminekus|pārejas|անցումային|გარდამავალ|経過(?:措置|規定)|過渡|geçici|geçiş hüküm", re.I
)
_ON_TIME = re.compile(
    _PASSING.pattern
    + r"|commencement|entry into force|com(?:ing|es?) into (?:force|operation)|effective date|applicability|^application$|application of (?:this |the )?(?:act|law|amend|title|part|regulation)|\brepeals?\b|^revocations?\b(?! of)|amending|\bamendments? (?:of|to)\b|consequential (?:amend|provision)"
    r"|disposici[oó]n(?:es)? (?:final|adicional|derogatoria)|derogator|entrada en vigor|vigencia|entrada em vigor|norma revogat|^revogação$|disposiç\w+ fina|norma final"
    r"|entrée en vigueur|^abrogation|dispositions? finales?|dispositions? modificatives?"
    r"|in-?\s?kraft-?\s?treten|außer-?kraft|schluss(?:bestimmung|vorschrift|artikel)|^aufhebung(?: bisherig|$)|änderung(?:en)? (?:bisherig|anderer|sonstiger|de[sr] \w*(?:gesetz|verordnung))"
    r"|inwerkingtreding|slotbepaling|slotartikel|intrekking (?:van )?(?:wet|besluit|regeling)"
    r"|końcow|wejści\w+ w życie|uchylając|dostosowuj|účinnos?t|závěrečn|záverečn|zrušovac"
    r"|ikraft|i kraft|iverksetj|voimaantulo|kumottav|jõustumi|rakendussät|lõppsät|noslēguma|stāšanās spēkā"
    r"|եզրափակիչ|ուժի մեջ|დასკვნით|ამოქმედებ|附則|施行|yürürlü[kğ]", re.I
)
# Notes that can change whom or when a provision covers are shown before the others.
_WEIGHTY = re.compile(rf"{_ON_TIME.pattern}|t[eé]ngase en cuenta|\bnul|anul|annul|inconstituc|unconstitut|suspen|only|purposes|unless|until|before|with effect|\bvor\b|\bvoor\b|\bavant\b|\bantes\b", re.I)


@dataclass(frozen=True)
class Named:
    """A provision of an act: what --article takes, its title, and whether it says something on time."""

    name: str
    title: str = ""
    on_time: bool = False


# ---------------- what is asked for ----------------


# In "Schedule 1, provision 5", "LGBl. 2020 Nr. 33, Art. 1", "Art. 9, BGBl. I Nr. 3/2005" and "4:12a, eerste lid" the comma stands inside one name.
_HOLDS_OTHERS = re.compile(r"(?:sch|annex|anexo|anhang|anlage|appendix|bijlage|bilag|allegato|liite|příloha|príloha|[BL]GBl)", re.I)
_HELD = re.compile(r"(?:provision|sections?|ss?\b|paragraph|para|clause|rule|part|art|§|[IVX]+\.)", re.I)
_GOES_ON = re.compile(r"(?:[BL]?GBl|(?:\w+ )?lid\b|(?:abs|satz|lit|apartado|párrafo|letra|al(?:in[eé]a)?|n\.º|alínea|odst|ods|písm|ust|pkt|stk|mom)\b)", re.I)


def split(value: str, place: str) -> list[str]:
    """The provisions in one --article. A section of a US state can have a comma in its number, such as 47-3,101."""
    out: list[str] = []
    for part in filter(None, map(str.strip, re.split(r",\s+" if place.startswith("us") else ",", value))):
        if out and (_GOES_ON.match(part) or _HOLDS_OTHERS.match(out[-1]) and _HELD.match(part)):
            out[-1] += f", {part}"
        else:
            out.append(part)
    return out


def without_article(typed: list[str]) -> tuple[list[str], list[str]]:
    """(the command without --article, --out and --json, every value that --article had)"""
    left: list[str] = []
    values: list[str] = []
    words = iter(typed)
    for word in words:
        flag, given, value = word.partition("=")
        if len(flag) > 3 and "--article".startswith(flag):
            values.append(value if given else next(words, ""))
        elif len(flag) > 2 and "--out".startswith(flag):
            next(words, "") if not given else None
        elif word != "--json":
            left.append(word)
    return left, values


# ---------------- the provisions of the act ----------------


def _eu_names(text: str) -> list[Named]:
    lines = text.splitlines()
    rules = eu_articles.rule_articles(text)
    out = []
    for number, (a, _) in eu_articles.act_articles(text).items():
        title = lines[a + 1].strip() if a + 1 < len(lines) else ""
        out.append(Named(number, title if len(title) < 120 and not re.match(r"\d|.*[.;:]$", title) else "", number in rules))
    return out


def names(place: str, act: str, command: list[str], run: Run) -> list[Named]:
    """Every provision of the act of this command without --article. [] when the pages that were fetched already do not hold it."""
    if place == "boe":
        from fazan import boe

        titles: list[str] = []
        _http.call_command([], lambda: titles.extend(str(b.get("titulo") or b.get("id") or "") for b in getattr(boe.whole(act, ttl_s=_law.FRESH_S), "index", [])))
        return [Named(t, "", bool(_ON_TIME.search(t))) for t in titles]
    if place == "uk":
        from fazan.uk import contents

        listed: list[tuple[str, str]] = []
        _http.call_command([], lambda: listed.extend(contents(act)))
        return [Named(name, title, bool(_ON_TIME.search(title))) for name, title in listed]
    with tempfile.TemporaryDirectory() as folder:
        whole = run(command, out=folder, offline=True)
        if whole.code or not whole.records or not str(whole.records[-1]["path"]).endswith(".md"):
            return []
        body = Path(whole.records[-1]["path"]).read_text(encoding="utf-8").partition("\n---\n")[2]
    if place in _EU:
        return _eu_names(body)
    held: dict[str, dict[str, tuple[str, bool]]] = {}  # label -> {id: (title, whether it is in force)}
    for line in body.splitlines():
        if m := re.fullmatch(r"### (\S+) — (.*?)(?: \[([^\[\]]*(?:\[[^\]]*\])?[^\[\]]*)\])?", line):
            label, _, title = m[2].partition(": ")
            held.setdefault(label, {})[m[1]] = title.strip(), "NOT IN FORCE" not in (m[3] or "")
    every = {pid for ids in held.values() for pid in ids}
    out = []
    for label, ids in held.items():
        for pid, (title, holds) in ids.items():
            if holds and len(ids) == 1 and not any(other.endswith(f"_{pid}") for other in every):
                out.append(Named(label, title, bool(_ON_TIME.search(f"{label} {title}"))))
            elif holds:  # two provisions have this label, as in an act and the code in its annex: only their ids say which one
                out.append(Named(f"#{pid}" if place == "nl" else pid, f"{label} {title}".strip(), bool(_ON_TIME.search(f"{label} {title}"))))
    return out


def _said(n: Named) -> str:
    return f'"{n.name}"' + (f" {n.title[:80]}" if n.title else "")


def on_time(act: str, all_of_them: list[Named], shown: Iterable[str]) -> str:
    """One line on the provisions that can change the answer and were not printed."""
    if not all_of_them:
        return f"NOT LOOKED FOR: the transitional, final and amending provisions of {act}, which can change what the words above mean for your dates. The pages read so far do not list them. For the dates of a case, `fazan compare` looks for them"
    seen = {_plain(s) for s in shown}
    rest = [n for n in all_of_them if _plain(n.name) not in seen]
    found = sorted((n for n in rest if n.on_time), key=lambda n: 0 if _PASSING.search(f"{n.name} {n.title}") else 2 if "adicional" in n.name else 1)
    if not found:  # many acts say it in their last provisions, under no title
        last = [n for n in rest if re.search(r"\d", n.name) and not re.match(r"(?:part|chapter|title|division)\b", n.name, re.I)][-2:]
        where = "Many acts have them last, and others in the act that made the change: " + "; ".join(map(_said, last)) if last else "The same command without --article saves the whole act"
        return f"RULES ON TIME: no title in {act} names a transitional, final or amending provision that is not printed above. {where}"
    return (
        f"RULES ON TIME of {act}, not printed (transitional, final, additional, amending): " + "; ".join(map(_said, found[:MAX_NAMED]))
        + (f"; and {len(found) - MAX_NAMED} more" if len(found) > MAX_NAMED else "")
        + ". Read those that can touch your dates: the same command with --article, or without it to save the whole act"
        + (". An act that changed this one can have rules of its own" if _PASSING.search(f"{found[0].name} {found[0].title}") else ". No title says that it is transitional: such rules can also stand in the last provisions, or in the act that made a change")
    )


def _plain(name: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", name.casefold()).split())


def close(asked: str, all_of_them: list[Named]) -> list[Named]:
    """The provisions whose names are nearest to one that the act does not have."""
    wanted, plain = _plain(asked), {n.name: _plain(f"{n.name}") for n in all_of_them}
    numbers = lambda name: tuple(int(d) for d in re.findall(r"\d+", name))  # noqa: E731  7:668a is (7, 668)
    at = numbers(wanted)
    kind = [n for n in all_of_them if n.on_time] if _ON_TIME.search(asked) or re.fullmatch(r"d[tfad][ -]?\w*", wanted) else []
    same_number = [n for n in all_of_them if at and numbers(plain[n.name])[: len(at)] == at]
    alike = set(difflib.get_close_matches(wanted, plain.values(), 6, 0.6))
    out = [*kind[:15], *same_number[:8], *(n for n in all_of_them if plain[n.name] in alike)]
    if at and not kind and not same_number:  # the numbers on both sides of it, in the same book or title
        beside = [(abs(held[-1] - at[-1]), n) for n in all_of_them if (held := numbers(plain[n.name])) and len(held) == len(at) and held[:-1] == at[:-1]]
        out = [*(n for _, n in sorted(beside, key=lambda one: one[0])[:4]), *out[:4]]
    return list(dict.fromkeys(out)) or (all_of_them[:3] + all_of_them[-3:] if len(all_of_them) > 6 else all_of_them)


def hint(asked: str, all_of_them: list[Named]) -> str:
    near = close(asked, all_of_them)
    return f"No provision was chosen in place of {asked!r}. The nearest names in this act: " + "; ".join(map(_said, near)) if near else ""


def _unnamed(call: Call) -> bool:
    """Whether a provision was not found, and the error names no others yet."""
    return call.code in (EXIT_NOT_FOUND, EXIT_USAGE) and not re.search(r"Closest matches: |Matches: ", call.error)


def nearest(place: str, act: str, asked: str | None, call: Call, run: Run) -> list[str]:
    """What to add to the error of a provision that was not found."""
    if not asked or not _unnamed(call):
        return []
    return [told for told in [hint(asked, names(place, act, [place, "text", act], run))] if told]


# ---------------- the words ----------------


def _cut(lines: list[str], most: int) -> tuple[list[str], int]:
    """(the lines that fit, how many of all were taken whole)"""
    out: list[str] = []
    for n, line in enumerate(lines):
        if len(line) + 1 > most:
            if most >= 200 and (part := line[:most].rpartition(" ")[0]):  # as much of a long paragraph as fits
                out.append(f"{part} [...]")
            return out, n
        most -= len(line) + 1
        out.append(line)
    return out, len(lines)


def words(lines: list[str], first: int, file: str, most: int) -> list[str]:
    """The lines of a provision, the first of which is line `first` of the file, as they are shown: the words up to a limit, the marks of
    every heading, and the notes of the editors."""
    law = [(n, line) for n, line in enumerate(lines, first) if line.strip() and not passages.is_note(line)]
    notes = [(n, line) for n, line in enumerate(lines, first) if passages.is_note(line)]
    shown, taken = _cut([line for _, line in law], most)
    out = list(shown)
    if taken < len(law):
        rest = law[taken:]
        out.append(f"NOT SHOWN: {sum(len(line) + 1 for _, line in rest)} characters more of these words. Read the rest in {file} from line {rest[0][0]} to {rest[-1][0]}")
        out += [f"{line} (line {n})" for n, line in rest if line.startswith("### ")]
    kept: set[int] = set()
    room = min(NOTES, most)  # on a full screen they are only counted: the program of an agent would cut them without a word
    for n, line in sorted(notes, key=lambda note: not _WEIGHTY.search(note[1])):
        if len(line) + 1 <= room:
            room -= len(line) + 1
            kept.add(n)
    out += [line for n, line in notes if n in kept]
    if hidden := [n for n, _ in notes if n not in kept]:
        out.append(f"NOT SHOWN: {len(hidden)} more notes of the editors, in {file} from line {hidden[0]}")
    return out


def _of_eu(lines: list[str], first: int, asked: str, file: str, most: int) -> list[str] | str:
    """One article of the text of an EU act, with the corrigenda printed below the act; or why it cannot be shown."""
    text = "\n".join(lines)
    number = eu_articles.article_name(asked)
    place = eu_articles.find_article(text, asked)
    if place is None:
        annexes = [f"line {n}: {line}" for n, line in enumerate(lines, first) if re.match(r"(?:ANNEXE?|ANEXO)\b.{0,20}$", line)]
        return f"this text has no article {asked!r}" + (f". Only articles are cut out here; its annexes begin at {'; '.join(annexes[:8])} of {file}" if annexes else "")
    a, b = place.start, place.end
    if place.twin is not None:
        return f"two articles have the number {number}: the act also prints articles of another act. They begin at lines {first + min(a, place.twin)} and {first + max(a, place.twin)} of {file}. Read both in the file"
    if place.or_end is not None:
        return f"where article {number} ends is not certain: two headings can be that of the next article, at lines {first + min(b, place.or_end)} and {first + max(b, place.or_end)} of {file}, and one of them belongs to another act. Read it there from line {first + a}"
    if place.inside:
        where = f"inside article {place.inside}, which writes it into another act" if place.inside != "another" else "among the words of another act"
        return f"this act has no article {number} of its own. The one at line {first + a} of {file} stands {where}. Read it there"
    out = words(lines[a:b], first + a, file, most)
    starts = [n for n, line in enumerate(lines) if line.startswith("### CORRIGENDUM")]
    for start, end in zip(starts, [*starts[1:], len(lines)]):
        if re.search(rf"\b(?:Article|Artículo|artículo|article)s? [^.]{{0,40}}\b{re.escape(number.split()[0])}\b", "\n".join(lines[start:end])):
            out += words(lines[start:end], first + start, file, NOTES)
        else:
            out.append(f"{lines[start]}: does not seem to name article {number}, see line {first + start} of {file}")
    return out


# ---------------- the command ----------------


def show(typed: list[str], asked_for: Any, run: Run) -> None:
    """`typed`: the words of the command after `law`. Prints words and receipts, and ends the run with the first error."""
    command, values = without_article(typed)
    place, act = asked_for.source, str(getattr(asked_for, "id", None) or asked_for.celex)
    eu = place in _EU
    asked = list(dict.fromkeys(part for value in values for part in split(value, place)))
    if values and not asked:
        die("--article needs the number of a provision", EXIT_USAGE, tool=TOOL)
    if eu and asked and asked_for.lang.upper() not in eu_articles.LANGS:
        die(f"the articles of an EU act are only recognised in {', '.join(eu_articles.LANGS)}, not in {asked_for.lang.upper()}: ask for the article in one of these, or for the whole text without --article", EXIT_USAGE, tool=TOOL)
    # The text of an EU act comes whole, and is saved whole: its articles are looked for in the file.
    fetches: list[tuple[str | None, list[str | None]]] = [(None, [*asked] or [None])] if eu else [(one, [one]) for one in asked or [None]]
    code, reason, left, held = EXIT_OK, "", SCREEN, ""
    shown: list[str] = []
    seen: set[str] = set()
    errors: list[tuple[int, str]] = []

    with _http.run_cache():
        found: list[Named] | None = None

        def listed() -> list[Named]:
            nonlocal found
            if found is None:
                found = names(place, act, command, run)
            return found

        for at, (one, parts) in enumerate(fetches):
            call = run([*command, *(["--article", one] if one else [])], out=asked_for.out, echo=True)
            for record in call.records:
                file = str(record["path"])
                if file in seen:
                    print(f"{one!r} is a provision that stands above already")
                    continue
                seen.add(file)
                if held:
                    print(held, flush=True)
                for part in parts:
                    if not (part or record.get("article") or getattr(asked_for, "block", None)):
                        # A model that did not see where the file is looked for it on the whole disk.
                        _http.info(f"the whole act is saved in {Path(file).resolve()}: search there{', or add --article to print a provision' if not eu or asked_for.lang.upper() in eu_articles.LANGS else ''}", tool=TOOL)
                        continue
                    out, fault = _printed(record, part if eu else None, min(ALONE if len(asked) < 3 else EACH, max(left, 0)))
                    if fault:
                        _http.info(f"ERROR: {act}: {fault}. {hint(part or '', listed())}", tool=TOOL)
                        code, reason = code or EXIT_NOT_FOUND, reason or fault
                    elif fazan.short_receipts:
                        left -= sum(len(line) + 1 for line in out)
                        shown += [str(name) for name in (part, record.get("article")) if name]
                        shown += [m[1] for line in out if (m := re.match(r"### \S+ — (.*?)(?:: .*)?(?: \[.*)?$", line))]
                        print("\n".join(out), flush=True)
                held = json.dumps(receipt.short(record) if fazan.short_receipts else record, ensure_ascii=False)
            if not call.code:
                continue
            code, reason = code or call.code, reason or call.error
            if call.code == EXIT_INTERNAL:
                print(call.error, file=sys.stderr, flush=True)
            if one and _unnamed(call) and (near := hint(one, listed())):
                _http.info(near, tool=TOOL)
            errors.append((call.code, call.error))
            same = errors.count(errors[-1]) > 1 or [c for c, _ in errors[-2:]] == [EXIT_UPSTREAM] * 2
            if same and fetches[at + 1 :]:
                _http.info(f"NOT LOOKED UP, for the same reason: {', '.join(str(one) for one, _ in fetches[at + 1 :])}", tool=TOOL)
                break
        if shown:
            print(on_time(act, listed(), shown), flush=True)
        if held:  # the last line, so that `tail -1` finds it
            print(held, flush=True)
    if code:
        raise _http.Stop(code, reason)


def _printed(record: dict[str, Any], eu_article: str | None, most: int) -> tuple[list[str], str]:
    """(the lines to print, why there are none)"""
    file = str(record["path"])
    if not file.endswith(".md"):
        return [], f"{file} is a PDF, in which no article can be told apart: read it with `fazan pdf-extract`"
    lines = Path(file).read_text(encoding="utf-8").splitlines()
    start = lines.index("---") + 1 if "---" in lines else 0
    if eu_article is None:
        return words(lines[start:], start + 1, file, most), ""
    out = _of_eu(lines[start:], start + 1, eu_article, file, most)
    return ([], out) if isinstance(out, str) else (out, "")
