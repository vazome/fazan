"""Things in an answer that look wrong and that only a reader can settle. They warn and never block."""
from __future__ import annotations

from datetime import date
import re

from fazan import passages
from fazan._law import DAY, MONTHS, _iso_date, dates_in
from fazan.quotes import LINK, around, cut

_NO_BEFORE = re.compile(r"\b(?:no(?! obstante)|not|never|nor|neither|cannot|ni|nunca|tampoco|salvo|excepto|unless|except|ne)(?:,? \w+){0,3}\W*$", re.I)
# "salvo que", "o en que", "unless": what the sentence goes on with can turn it round, or give another way.
_GOES_ON = re.compile(
    r"\b(?:salvo|excepto|a menos que|o en que|sin perjuicio|siempre que|unless|except|provided that|without prejudice"
    r"|sauf|à moins que|à condition que|sans préjudice)\b", re.I
)
_ARTICLES = re.compile(r"(?:\bart(?:[ií]culos?|icles?|s?\.?)|§+)\s*(\d+(?:[^\W\d_]*\s*(?:,|and|y|et|to|a|-|–)\s*\d+)*)", re.I)
_SHORT = r"(?<!\bart)(?<!\barts)(?<!\bn[uú]m)(?<!\bno)(?<!\bnos)(?<!\bpara)"  # "art. 30" does not end a sentence
_PARTY = re.compile(r"^\W*(?:[IVXLC]+\.?\s*|[A-Z0-9]{1,2}\.\s*)*(?:antecedentes|alegaciones|(?:the )?(?:applicants?|government|parties)['’]?s?['’]? (?:submissions|arguments)|submissions of|arguments of|(?:dissenting|concurring|separate) opinion|(?:joint )?(?:partly )?(?:dissenting|concurring)|votos? particular)", re.I)
_COURT = re.compile(r"^\W*(?:[IVXLC]+\.?\s*|[A-Z0-9]{1,2}\.\s*)*(?:fundamentos|fallo|the law|(?:the )?(?:grand chamber|chamber|court)['’]s |findings of|for these reasons|parte dispositiva|on those grounds)", re.I)
_SAID_BY = re.compile(r"\b(?:argu|claim(?:s|ed) |submi|contend|alleg|aleg|dissent|minority|voto|opinion|antecedente|recurrente|demandante|according to the (?!court))", re.I)
_WEEKDAYS = {name: n % 7 for n, name in enumerate("monday tuesday wednesday thursday friday saturday sunday lunes martes miércoles jueves viernes sábado domingo lunes martes miercoles jueves viernes sabado domingo lundi mardi mercredi jeudi vendredi samedi dimanche".split())}
_DAY = re.compile(rf"\b(?:({'|'.join(_WEEKDAYS)}),?\s+)?(?:the |el |le )?(\d{{1,2}})(?:st|nd|rd|th|er|º)?\s+(?:de\s+)?({'|'.join(MONTHS)})\b(?:,?\s+(?:del?\s+)?(\d{{4}}))?", re.I)


def of_quotation(body: str, quote: str, line: int, told: str) -> str:
    """Whether the sentence quoted says "no" just before the quotation, or goes on with an exception after it. `told`: all quotations of the answer."""
    before, skipped, after = around(body, quote, line)
    if no := _NO_BEFORE.search(re.split(rf"{_SHORT}[.;:] ", before, flags=re.I)[-1]):
        return f"the words just before this quotation are \"{no[0].strip()}\", and the answer leaves them out: {cut(quote)}"
    rest = re.split(rf"{_SHORT}[.;:](?: |$)", after, maxsplit=1, flags=re.I)[0]
    if left := _GOES_ON.search(skipped[:160]) or _NO_BEFORE.search(skipped):
        return f"the part left out with [...] holds \"{skipped[max(0, left.start() - 60):left.start() + 160].strip()}\". Say it if it touches the case: {cut(quote)}"
    if (more := _GOES_ON.search(rest)) and rest[more.start() : more.start() + 40].rstrip(".;: ") not in told:
        return f"the sentence goes on after this quotation, with \"{rest[max(0, more.start() - 60):more.start() + 160].strip()}\". Say it if it touches the case: {cut(quote)}"
    return ""


def of_label(label: str, body: str, line: int, quote: str) -> str:
    """Whether a link names another article than the one its words stand in."""
    here = re.match(r"### \S+ — Art[ií]culo (\d+)|### \S+ Article (\d+)", passages.at(passages.read(body), line).heading)
    named = re.findall(r"\d+", " ".join(_ARTICLES.findall(label)))
    if re.search(r"\d\s*(?:to|a|-|–)\s*\d", label):
        return ""  # a range
    if here and named and (number := here[1] or here[2]) not in named:
        return f"the link says \"{label}\", but these words stand in Article {number}: {cut(quote)}"
    return ""


def of_speaker(body: str, places: list[int], quote: str, paragraph: str) -> str:
    """Whether words from a judgment are only those of a party or of a dissent, and the answer does not say so."""
    lines, under = [line if len(line) < 120 and not re.search(r"[a-z]{3}\.$", line) else "" for line in body.splitlines()], ""  # headings only
    for line in places:
        under = next((above for above in reversed(lines[: line + 1]) if _COURT.match(above) or _PARTY.match(above)), "")
        if not _PARTY.match(under):
            return ""
    return f"these words stand under \"{under.strip()[:60]}\", so they may not be the court's own: {cut(quote)}" if under and not _SAID_BY.search(paragraph) else ""


def of_dates(answer: str, events: dict[str, str]) -> list[str]:
    """Weekdays that do not fit; facts of the opening with another date than the case; an opening whose dates the reasoning never comes back to."""
    text = LINK.sub(r"\1", answer).replace("*", "")
    months = {n: name for name, n in reversed(MONTHS.items())}
    text = re.sub(r"\b(\d{4})-(\d\d)-(\d\d)\b", lambda m: f"{int(m[3])} {months[int(m[2])]} {m[1]}" if int(m[2]) in months else m[0], text)
    out = []
    years = {int(y) for *_, y in _DAY.findall(text) if y} | {int(d[:4]) for d in events.values()}  # of dates, not of laws
    for weekday, day, month, year in _DAY.findall(text):
        if not weekday:
            continue
        fits = set()
        for y in [int(year)] if year else years:
            try:
                fits.add(date(y, MONTHS[month.lower()], int(day)).weekday())
            except ValueError:
                pass
        if (years or year) and _WEEKDAYS[weekday.lower()] not in fits:
            out.append(f"{day} {month} {year}".strip() + f" is not a {weekday}")
    parts = re.split(r"^#{1,6} (.*)$", text, flags=re.M)
    parts = [p for p in zip(["", *parts[1::2]], parts[::2]) if p[1].strip()] if len(parts) > 1 else [("", p) for p in text.split("\n\n") if p.strip()]
    # The opening ends with the section called the answer; without one, it is the first two parts.
    ends = next((n for n, (name, _) in enumerate(parts[:3], 1) if re.search(r"\banswer|respuesta|conclusi", name, re.I)), 2)
    opening, reasons = ("\n".join(p for _, p in some) for some in (parts[:ends], parts[ends:]))
    for name, day in events.items():
        said = re.search(rf"(?<!of the )(?<!de la )(?<!del )\b{re.sub('[-_]+', '[-_ ]', name)}\b(?:\s+[^\W\d]+){{0,3}}:?\s+({DAY})", opening, re.I)
        if said and not re.search(r"\b(?:after|before|until|since|desde|hasta|antes|después|despues)\b", said[0], re.I) and dates_in(said[1]) != [day]:
            out.append(f"the answer says \"{said[0]}\", but {name} is {_iso_date(day)} in the case file")
    known = {(int(d[6:]), int(d[4:6])) for d in events.values()}
    first, later = ({(int(d), MONTHS[m.lower()]) for _, d, m, _ in _DAY.findall(part)} - known for part in (opening, reasons))
    if first and later and not first & later:
        out.append(f"no date of the opening ({', '.join(f'{d}/{m}' for d, m in sorted(first))}) comes back in the reasoning: check which one is right")
    return out
