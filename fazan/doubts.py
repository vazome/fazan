"""Checks for answer text: most warn for a reader to settle, while direct deadline contradictions block."""
from __future__ import annotations

from datetime import date, timedelta
import re
from typing import Any

from fazan import japanese, passages
from fazan._law import DAY, MONTHS, _iso_date, dates_in
from fazan.deadline import REGIMES
from fazan.quotes import LINK, around, cut, flat

_NO_BEFORE = re.compile(r"\b(?:no(?! obstante)|not|never|nor|neither|cannot|ni|nunca|tampoco|salvo|excepto|unless|except|ne)(?:,? \w+){0,3}\W*$", re.I)
# "salvo que", "o en que", "unless": what the sentence goes on with can turn it round, or give another way.
_GOES_ON = re.compile(
    r"\b(?:salvo|excepto|a menos que|o en que|sin perjuicio|siempre que|unless|except|provided that|without prejudice"
    r"|sauf|à moins que|à condition que|sans préjudice)\b", re.I
)
_ARTICLES = re.compile(r"(?:\bart(?:[ií]culos?|icles?|ikel[ns]?|icol[oi]|igos?|s?\.?)|\bsections?|\bss?\.|§+)\s*(\d+(?:[^\W\d_]*\s*(?:,|and|y|et|to|a|-|–)\s*\d+)*)", re.I)
_SHORT = r"(?<!\bart)(?<!\barts)(?<!\bn[uú]m)(?<!\bno)(?<!\bnos)(?<!\bpara)"  # "art. 30" does not end a sentence
# The number before a heading can be read in one way only: a downloaded line of 100 numerals must not stall the check.
_NUMBER = r"(?:[IVXLC]+\s+|(?:[IVXLC]{3,}|[A-Z0-9]{1,2})\.\s*)*"
_PARTY = re.compile(rf"^\W*{_NUMBER}(?:antecedentes|alegaciones|(?:the )?(?:applicants?|government|parties)['’]?s?['’]? (?:submissions|arguments)|submissions of|arguments of|(?:dissenting|concurring|separate) opinion|(?:joint )?(?:partly )?(?:dissenting|concurring)|votos? particular)", re.I)
_COURT = re.compile(rf"^\W*{_NUMBER}(?:fundamentos|fallo|the law|(?:the )?(?:grand chamber|chamber|court)['’]s |findings of|for these reasons|parte dispositiva|on those grounds)", re.I)
# Tribunals of the UK name the parties by their role, and open with a summary. These headings take their whole line, since a text from a PDF has broken lines that begin like them.
_ROLE = r"(?:appellant|claimant|respondent|applicant|employer|employee|landlord|tenant|commissioner|council|authority|hmrc|secretary of state|part(?:y|ie))(?:s['’]|['’]s|['’])?"
_PARTY_LINE = re.compile(
    rf"^\W*{_NUMBER}(?:(?:the )?(?:{_ROLE} )?(?:submissions|arguments|contentions)|(?:the )?{_ROLE} (?:case|grounds(?: of appeal)?)|(?:the )?grounds of appeal(?: and the {_ROLE} submissions)?|(?-i:SUMMARY(?: OF DECISION)?)|tatbestand|abweichende meinung)\W*$", re.I
)
_COURT_LINE = re.compile(
    rf"^\W*{_NUMBER}(?:(?:the |my |our |(?:the )?(?:upper )?tribunal['’]s )?(?:discussion|analysis|reasoning|conclusions?|findings(?: of fact)?|decision|disposal|introduction|reasons(?: for (?:the )?decision)?)(?: and (?:conclusions?|analysis|decision))?|(?-i:[^a-z]*\b(?:JUDGE|JUSTICE)\b[^a-z]*)|tenor|(?:entscheidungs)?gründe)\W*$", re.I
)
_SAID_BY = re.compile(r"\b(?:argu|claim(?:s|ed) |submi|contend|alleg|aleg|dissent|minority|voto|opinion|antecedente|recurrente|demandante|according to the (?!court)|tatbestand|sondervotum|abweichende|vorgetragen|geltend|vorbring|vorgebracht|br(?:ingt|achte) vor\b)", re.I)
# German judgments report the parties and the court below among their own reasons, without a heading, often in the subjunctive of reported speech.
_GERMAN = re.compile(r"^## (?:Entscheidungsgründe|Gründe)$", re.M)
_OTHERS = r"(?:(?:Berufungs|Beschwerde|Land|Oberland|Amts|Arbeits|Landesarbeits|Finanz|Sozial|Landessozial|Verwaltungs|Oberverwaltungs|Vorder)(?:es)?gerichts?|Verwaltungsgerichtshofs?|LSG|LAG|FG|OVG|VGH|Vorinstanz|Revision|Kläger(?:in(?:nen)?|n|s)?|Beklagten?|Antragstell\w+|Antragsgegner\w*|Beschwerdeführ\w+|Beteiligten?|Finanzamts?|Anmelder\w*)"
_VIEW = r"(?:mein(?:t|en)|rüg(?:t|en)|(?:mach(?:t|en)|gemacht)\b.{0,200}?\bgeltend|geltend gemacht|tr(?:ägt|agen)\b.{0,200}?\bvor|vorgetragen|ausgeführt|der (?:Ansicht|Auffassung|Meinung))"
_REPORTED = re.compile(rf"\b{_OTHERS}\b.{{0,250}}?\b{_VIEW}\b|\b{_VIEW}\b.{{0,60}}?\b{_OTHERS}\b|\b[Nn]ach (?:Ansicht|Auffassung|Meinung) (?:de[rs] )?{_OTHERS}\b")
_SUBJUNCTIVE = re.compile(r"\b(?:(?<!\bes )sei(?! es\b)|seien|habe|könne|dürfe|müsse|werde|solle|wolle|gelte|liege|bestehe|stehe|komme|ergebe)\b")
_NAMED = re.compile(rf"\b{_OTHERS}\b|\b(?:lower courts?|courts? below|appeals? court|court of appeal|regional court|applicant|claimant|defendant|appellant)", re.I)
# Austrian decisions. The names of the parts come from RIS, or from the court with a number before them. "Begründung" opens the claims as well as the court's reasons, so it tells nothing.
_NUMBERED = r"^\W*(?:[IVXLC]+\.|[A-Z]\)?\.?|\d{1,2}(?:\.\d{1,2})*\.?)?\W*"
_PARTY_DE = re.compile(rf"{_NUMBERED}(?:Text \(before the court's own assessment\)|(?:\w+(?:, | und ))*\w*vorbringen\b[^.]*|(?:bisheriger )?verfahrens(?:gang|ablauf)\b[^.]*|antrag)\W*$", re.I)
_COURT_DE = re.compile(
    rf"{_NUMBERED}(?:spruch|\w*feststellungen\b[^.]*|beweiswürdigung\b[^.]*|(?:rechtliche |in )?(?:beurteilung|erwägungen|würdigung)|rechtslage|ergebnis|(?:zur )?zulässigkeit\b[^.]*"
    r"|(?:zu|in) der sache|kosten\w*|in rechtlicher hinsicht\b[^.]*|(?:der|das|die) [\w ]{3,80} hat [\w ,/§]{0,60}erwogen)\W*$", re.I
)
# French administrative decisions first tell the procedure and what each side says, and give the court's own reasons from one line on. "Considérant que" opens the reasons in the older form.
_REASONS_FR = re.compile(r"^\W*(?:considérant ce qui suit\W*$|considérant (?:que |qu'))", re.I)
_CLAIM_FR = re.compile(
    r"(?<!ce que )(?<!ce qu')(?<!que le )(?<!que la )(?<!que l')(?<!comme le )(?<!\bque )(?<!\bayant )\b(?:f(?:ait|ont|aisait|aisaient) (?:\w+ )?valoir\b|(?:soutien(?:t|nent)|soutenai(?:t|ent)|allègu(?:e|ent)|prétend(?:ent)?"
    r"|(?:a|ont) (?:soutenu|fait valoir)|rapporteure? publi(?:c|que) (?:a |conclu)\w*)\b[^.;]{0,80}?(?:\bqu(?:e\b|')|:))", re.I
)
_REJECTED_FR = re.compile(r"\bn(?:e |')(?:est|sont|était|étaient|serait)\b[^.;]{0,60}?\bfondée?s? à (?:soutenir|prétendre)\b|\bmoyens?\b[^.;]{0,60}?\btirée?s? de ce qu", re.I)
_BELOW_FR = re.compile(r"\b(?:tribunal administratif|premiers? juges?|juge des référés du tribunal|cour administrative d'appel|cour nationale du droit d'asile|la cour)\b[^.;]{0,200}?\b(?:a|ont|avait|avaient) (?:\w+ )?(?:jugé|estimé|considéré|relevé|retenu|déduit)\b", re.I)
_CASSATION_FR = re.compile(r"\ben (?:jugeant|estimant|considérant|retenant|déduisant)\b[^.;]*$", re.I)
_AGREES_FR = re.compile(r"\b(?:à bon droit|à juste titre|n'(?:a|ont) (?:pas|ni)|sans (?:commettre|entacher|dénaturer|erreur))\b", re.I)
_JUDGED_FR = re.compile(r"\bà tort\b|\berreur\b|\bdénatur|\bentaché", re.I)
# Here the court takes the word again, inside the sentence that began with the claim.
_TURN_FR = re.compile(r"\b(?:il (?:ne )?(?:ressort|résulte)|(?:il|elle)s? n(?:e |')(?:établi|appor|assorti|produi|justifi)\w*|toutefois|cependant|(?:cette|ces|la seule) (?:circonstances?|allégations?)|(?:ce|ces|un tel|de tels) moyens?|doi(?:t|vent) être écarté)", re.I)
_NAMED_FR = re.compile(r"\b(?:lower courts?|courts? below|first instance|applicant|claimant|appellant|defendant|requérant|premiers? juges|soutien|soutenu|fai(?:t|sait) valoir|font valoir|rapporteure? publi)", re.I)
_WEEKDAYS = {name: n % 7 for n, name in enumerate("monday tuesday wednesday thursday friday saturday sunday lunes martes miércoles jueves viernes sábado domingo lunes martes miercoles jueves viernes sabado domingo lundi mardi mercredi jeudi vendredi samedi dimanche".split())}
_DAY = re.compile(rf"\b(?:({'|'.join(_WEEKDAYS)}),?\s+)?(?:the |el |le )?(\d{{1,2}})(?:st|nd|rd|th|er|º)?\s+(?:de\s+)?({'|'.join(MONTHS)})\b(?:,?\s+(?:del?\s+)?(\d{{4}}))?", re.I)
_DEADLINE_CUE = re.compile(
    r"\b(?:deadlines?|last day|final day|expires?(?:\s+on)?|expired(?:\s+on)?|time limits?|due(?:\s+by|\s+on)?|have\s+until|until|must\s+(?:file|submit|send|appeal|respond|withdraw)\s+(?:within|by)|within\s+\d+\s+(?:calendar\s+|working\s+|business\s+)?(?:days?|months?|years?)"
    r"|plazos?|vencimientos?|vence|venci[oó]|último día|ultimo dia|hasta(?:\s+el)?|d[eé]lais?|date limite|jusqu['’]au)\b",
    re.I,
)
_PERIOD_CUE = re.compile(
    r"\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fourteen|fifteen|twenty|thirty|sixty|ninety"
    r"|un|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|doce|catorce|quince|veinte|treinta|sesenta|noventa"
    r"|deux|trois|quatre|cinq|sept|huit|neuf|dix|douze|quatorze|quinze|vingt|trente|soixante|quatre-vingt-dix)"
    r"[\s-]+(?:calendar\s+|working\s+|business\s+)?(?:days?|months?|years?|d[ií]as?(?:\s+naturales|\s+h[aá]biles)?|mes(?:es)?|a[ñn]os?|jours?|mois|ans?)\b",
    re.I,
)


def of_quotation(body: str, quote: str, line: int, told: str) -> str:
    """Whether the sentence quoted says "no" just before the quotation, or goes on with an exception after it. `told`: all quotations of the answer."""
    before, skipped, after = around(body, quote, line)
    if japanese.WRITTEN.search(quote):
        left = japanese.left_out(quote, skipped, after)
        return f"the sentence says more than this quotation, with \"{left}\". Say it if it touches the case: {cut(quote)}" if left and flat(left[:12]) not in told else ""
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
    here = re.match(r"### \S+ — (?:Art(?:[ií]culo|icle|ikel|icolo|igo)|§|Section) ?(\d+)|### \S+ Article (\d+)|### art(\d+)\S* — 第", passages.at(passages.read(body), line).heading)
    named = re.findall(r"\d+", " ".join(_ARTICLES.findall(label)))
    if re.search(r"\d\s*(?:to|a|-|–)\s*\d", label):
        return ""  # a range
    if here and named and (number := here[1] or here[2] or here[3]) not in named:
        return f"the link says \"{label}\", but these words stand in Article {number}: {cut(quote)}"
    return ""


def _by_party(line: str) -> bool:
    return bool(_PARTY.match(line) or _PARTY_LINE.match(line) or _PARTY_DE.match(line))


def _by_court(line: str) -> bool:
    return bool(_COURT.match(line) or _COURT_LINE.match(line) or _COURT_DE.match(line))


def _reported(lines: list[str], line: int, quote: str) -> bool:
    """Whether a paragraph of German reasons gives here what a party or the court below said."""
    text = lines[line]
    before = re.split(r"(?<=[a-zäöüß]{3})[.;] (?=[A-ZÄÖÜ])", text.partition(quote[:40])[0] + quote[:1])[-1][:-1] if quote[:40] in text else ""
    if _REPORTED.search(f"{before}{quote}"):
        return True
    if not _SUBJUNCTIVE.search(text):
        return False
    # The paragraphs above, up to the letter or numeral that opens this section ("A.", "II.").
    above = next((n for n in range(line, -1, -1) if lines[n].startswith("#") or re.fullmatch(r"[A-Z]{1,4}\.", lines[n])), 0)
    return bool(_SUBJUNCTIVE.search(quote)) or any(_REPORTED.search(p) and p.endswith(":") for p in lines[above:line])


def _reported_fr(lines: list[str], line: int, quote: str) -> bool:
    """Whether a paragraph of French reasons gives here what a party or the court below said, or a claim that the court rejects."""
    text, quote = flat(lines[line]), flat(quote)
    head, found, rest = text.partition(quote[:40])
    before = re.split(r"(?<=[^\W\d_]{3})[.;] (?=[A-ZÀ-Ý])", head + quote[:1])[-1][:-1] if found else ""
    after = re.split(r"[.;] ", rest)[0]
    if claims := list(_CLAIM_FR.finditer(before + quote)):
        return not _TURN_FR.search(before + quote, claims[-1].end())
    if (rejected := list(_REJECTED_FR.finditer(before))) and not _TURN_FR.search(before + quote, rejected[-1].end()):
        return True
    if _BELOW_FR.search(before + quote):
        return not (_AGREES_FR.search(before + quote) or _JUDGED_FR.search(quote))
    if _CASSATION_FR.search(before) and not _JUDGED_FR.search(quote):
        return not _AGREES_FR.search(quote + after)
    # An entry of a list belongs to the line that opens the list.
    opening = next((flat(above) for above in reversed(lines[:line]) if above.strip() and not re.match(r"\W*[-–•]", above)), "") if re.match(r"\W*[-–•]", text) else ""
    return opening.endswith(":") and bool(_CLAIM_FR.search(opening))


def _of_french(lines: list[str], reasons: int, places: list[int], quote: str, told: str) -> str:
    """`of_speaker` for a French administrative decision, whose own reasons begin at the line `reasons`."""
    if _SAID_BY.search(told) or _NAMED_FR.search(told) or any(n >= reasons and not _reported_fr(lines, n, quote) for n in places):
        return ""
    if min(places) < reasons:
        return f"these words stand before \"{lines[reasons].strip()[:60]}\", where the decision tells the procedure and what the parties say, so they may not be the court's own: {cut(quote)}"
    return f"the judgment seems to report here what a party or the court below said, and not its own view: {cut(quote)}"


def of_speaker(body: str, places: list[int], quote: str, paragraph: str) -> str:
    """Whether words from a judgment are only those of a party, of a court below or of a dissent, and the answer does not say so."""
    whole, told = body.splitlines(), paragraph.replace(quote, " ")  # a speaker named inside the quotation is not named by the answer
    if places and (reasons := next((n for n, line in enumerate(whole) if _REASONS_FR.match(line)), None)) is not None:
        return _of_french(whole, reasons, places, quote, told)
    lines, under = [line if len(line) < 120 and not re.search(r"[a-z]{3}\.$", line) else "" for line in whole], ""  # headings only
    for line in places:
        under = next((above for above in reversed(lines[: line + 1]) if _by_court(above) or _by_party(above)), "")
        if not _by_party(under):
            if _GERMAN.search(body) and all(_reported(whole, n, quote) for n in places) and not _SAID_BY.search(told) and not _NAMED.search(told):
                return f"the judgment seems to report here what a party or the court below said, and not its own view: {cut(quote)}"
            return ""
    return f"these words stand under \"{under.strip()[:60]}\", so they may not be the court's own: {cut(quote)}" if under and not _SAID_BY.search(told) else ""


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


_ABBR_MONTHS: dict[str, int] = {
    **MONTHS,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
    "ene": 1, "abr": 4, "ago": 8, "dic": 12, "janv": 1, "févr": 2, "fevr": 2, "avr": 4, "juil": 7, "déc": 12,
}
_MONTH_ALT = "|".join(sorted(_ABBR_MONTHS, key=len, reverse=True))
_WEEKDAY_ALT = "|".join(sorted(_WEEKDAYS, key=len, reverse=True))
_OPT_WEEKDAY = rf"(?:(?:{_WEEKDAY_ALT}),?\s+)?"
_DMY_WORD = rf"(?:(?:the |el |le )?\d{{1,2}}(?:st|nd|rd|th|er|º)?\s+(?:(?:of|de)\s+)?(?:{_MONTH_ALT})\.?(?:,?\s+(?:del?\s+)?\d{{4}})?)"
_MDY_WORD = rf"(?:(?:{_MONTH_ALT})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?)"
_ISO_STR = r"\d{4}-\d\d-\d\d"
_SLASH_STR = r"\d{1,2}[/.]\d{1,2}[/.]\d{4}"
_DATE_TOKEN = rf"(?:{_ISO_STR}|{_SLASH_STR}|{_DMY_WORD}|{_MDY_WORD})"
_ANY_DATE_RE = re.compile(rf"\b{_DATE_TOKEN}\b", re.I)
_DMY_RE = re.compile(rf"\b(?:the |el |le )?(\d{{1,2}})(?:st|nd|rd|th|er|º)?\s+(?:(?:of|de)\s+)?({_MONTH_ALT})\.?(?:,?\s+(?:del?\s+)?(\d{{4}}))?\b", re.I)
_MDY_RE = re.compile(rf"\b({_MONTH_ALT})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b", re.I)
_SLASH_RE = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b")
_QUOTED = re.compile(r'"[^"\n]{2,}"|«[^»\n]{2,}»|“[^”\n]{2,}”')
# Strip official act enactment dates ("Act of 5 May 2020", "Regulation (EU) 2026/1 of 3 October 2026", "Ley 39/2015, de 1 de octubre")
# without swallowing prose like "decision sets a deadline of 20 September 2026".
_ACT_DATE = re.compile(
    rf"\b(?:act|law|statute|decree|regulation|directive|order|judgment|ruling|decision|ley|real decreto|decreto|orden|reglamento|directiva|sentencia|loi|d[eé]cret)"
    rf"(?:\s+(?:\([A-Za-z,\s]{{1,25}}\)|no\.?|n[úu]m\.?|[A-Za-z0-9/\-\.]*\d[A-Za-z0-9/\-\.]*)){{0,5}},?\s+(?:of|de|del|du)\s+{_DATE_TOKEN}",
    re.I,
)
_PERIOD_WORD_RE = re.compile(r"\b(?:periods?|plazos?|d[eé]lais?)\b", re.I)
# Strong explicit deadline claims (block beside a linked `fazan deadline` record unless date is `deadline` or `grace_day`):
# - Direct `deadline of <date>` or `deadline: <date>`
# - Explicit deadline/period noun + bridge (without crossing start/narrative words like `desde`, `starts`, `empieza`, or `, pero`/`as the`)
# - Explicit expiry/lapse verb (`expires on`, `expires at midnight on`, `lapses on`)
# - Tight imperative filing/notice instructions with `by`/`before`/`on or before`/`no later than`/`until`
_NO_START_CROSS = r"(?:(?!\b(?:desde|starts?|started|begins?|began|empieza|comienza|inicia|pero|but|as\s+the)\b)[^.;\n])"
_OPT_ADV = r"(?:\s+(?:therefore|thus|now|actually|por\s+tanto|entonces))?"
_STRONG_DEADLINE_AFTER = re.compile(
    rf"\b(?:deadlines?|last day|final day|time limits?|plazos?|vencimientos?|último día|ultimo dia|d[eé]lais?|date limite)\s*(?:of|:)\s*{_OPT_WEEKDAY}({_DATE_TOKEN})\b"
    rf"|\b(?:deadlines?|last day|final day|time limits?|withdrawal\s+period|appeal\s+period|limitation\s+period|grace\s+period|right\s+to\s+(?:withdraw|appeal|claim|file)|plazos?|vencimientos?|último día|ultimo dia|d[eé]lais?|date limite)\b"
    rf"{_NO_START_CROSS}{{0,45}}?"
    rf"\b(?:(?:is|was|are|were|will\s+be|es|ser[aá]){_OPT_ADV}(?:\s+el)?|ends?(?:\s+on)?|ended(?:\s+on)?|expires?(?:\s+at\s+\w+)?(?:\s+on)?|expired(?:\s+on)?|lapses?(?:\s+on)?|falls?\s+on|passed\s+on|would\s+be|runs?\s+(?:to|until)|on\s+or\s+before|no\s+later\s+than|before|until|(?:termin|finaliz|acab|expir)(?:a|[oó]|ar[aá])(?:\s+el)?|venc(?:e|i[oó]|er[aá])(?:\s+el)?|est(?:\s+le)?|al|hasta(?:\s+el)?|au|jusqu['’]au)\s+"
    rf"{_OPT_WEEKDAY}({_DATE_TOKEN})\b"
    rf"|\b(?:expires?|expired|lapses?)\s+(?:(?:at\s+\w+\s+)?on\s+)?{_OPT_WEEKDAY}({_DATE_TOKEN})\b"
    rf"|\b(?:must\s+(?:file|submit|send|appeal|respond|withdraw)|(?:file|submit|send)\s+(?:the\s+|your\s+)?(?:notice|claim|appeal|application|withdrawal|form))\s+"
    rf"(?:on\s+or\s+before|no\s+later\s+than|by|before|until)\s+{_OPT_WEEKDAY}({_DATE_TOKEN})\b",
    re.I,
)
_STRONG_DEADLINE_BEFORE = re.compile(
    rf"\b({_DATE_TOKEN})\b[^.;\n]{{0,25}}?\b(?:is|was)\s+(?:the\s+)?(?:last|final)\s+day\b"
    rf"|\b({_DATE_TOKEN})\b[^.;\n]{{0,15}}?\b(?:is|was)\s+(?:the|your)\s+deadline\b",
    re.I,
)
# Weaker deadline-adjacent cues (warn rather than block beside a linked record to avoid false blocks on narrative dates).
_WEAK_DEADLINE_AFTER = re.compile(
    rf"\b(?:due\s+(?:by|on)|have\s+until|no\s+later\s+than|until|by)\s+{_OPT_WEEKDAY}({_DATE_TOKEN})\b",
    re.I,
)


def _resolve_month_day(month: int, day: int, default_years: set[int] | None, prefer_dates: set[str] | None) -> str | None:
    if not default_years:
        return None
    candidates: list[str] = []
    for y in sorted(default_years, reverse=True):
        try:
            candidates.append(date(y, month, day).strftime("%Y%m%d"))
        except ValueError:
            continue
    if not candidates:
        return None
    if prefer_dates:
        for c in candidates:
            if c in prefer_dates:
                return c
    return candidates[0]


def _parse_date_token(token: str, default_years: set[int] | None = None, prefer_dates: set[str] | None = None) -> str | None:
    tok = token.strip()
    if m := re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", tok):
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).strftime("%Y%m%d")
        except ValueError:
            return None
    if m := _SLASH_RE.fullmatch(tok):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            try:
                return date(y, mo, d).strftime("%Y%m%d")
            except ValueError:
                return None
        return None
    if m := _DMY_RE.fullmatch(tok):
        mo = _ABBR_MONTHS.get(m.group(2).lower())
        if mo:
            if m.group(3):
                try:
                    return date(int(m.group(3)), mo, int(m.group(1))).strftime("%Y%m%d")
                except ValueError:
                    return None
            return _resolve_month_day(mo, int(m.group(1)), default_years, prefer_dates)
    if m := _MDY_RE.fullmatch(tok):
        mo = _ABBR_MONTHS.get(m.group(1).lower())
        if mo:
            if m.group(3):
                try:
                    return date(int(m.group(3)), mo, int(m.group(2))).strftime("%Y%m%d")
                except ValueError:
                    return None
            return _resolve_month_day(mo, int(m.group(2)), default_years, prefer_dates)
    return None


def _dates_in_prose(
    text: str,
    *,
    default_years: set[int] | None = None,
    prefer_dates: set[str] | None = None,
) -> tuple[set[str], set[str], set[str]]:
    """Return (all_prose_dates, strong_deadline_dates, weak_deadline_dates) in YYYYMMDD from unquoted prose."""
    clean = _ACT_DATE.sub(" ", _QUOTED.sub(" ", text))
    found = set(dates_in(clean))
    for m in _ANY_DATE_RE.finditer(clean):
        if parsed := _parse_date_token(m.group(0), default_years, prefer_dates):
            found.add(parsed)
    strong: set[str] = set()
    for m in _STRONG_DEADLINE_AFTER.finditer(clean):
        tok = m.group(1) or m.group(2) or m.group(3) or m.group(4)
        if tok and (parsed := _parse_date_token(tok, default_years, prefer_dates)):
            strong.add(parsed)
    for m in _STRONG_DEADLINE_BEFORE.finditer(clean):
        tok = m.group(1) or m.group(2)
        if tok and (parsed := _parse_date_token(tok, default_years, prefer_dates)):
            strong.add(parsed)
    weak: set[str] = set()
    for m in _WEAK_DEADLINE_AFTER.finditer(clean):
        if parsed := _parse_date_token(m.group(1), default_years, prefer_dates):
            weak.add(parsed)
    return found, strong, weak


def _years_of(dates: set[str]) -> set[int]:
    return {int(d[:4]) for d in dates if len(d) >= 4 and d[:4].isdigit()}


def of_deadlines(
    units: list[Any],
    bare: list[str],
    deadline_records: dict[str, dict[str, Any]],
    events: dict[str, str] | None = None,
) -> tuple[list[tuple[str, str]], list[str]]:
    """Check each paragraph that asserts a deadline: block explicit contradictions with a linked `fazan://deadline` record
    (even when the record itself is quoted beside a wrong prose date, or written without a year), and warn on unexplained or unlinked deadline dates."""
    problems: list[tuple[str, str]] = []
    warnings: list[str] = []
    event_dates = {str(v).replace("-", "") for v in (events or {}).values() if v}
    known_last_days = {
        d.replace("-", "")
        for rec in deadline_records.values()
        for d in (rec.get("deadline"), rec.get("grace_day"))
        if d
    }
    known_all_dates = set(known_last_days) | event_dates | {
        str(rec.get("start") or "").replace("-", "") for rec in deadline_records.values() if rec.get("start")
    }
    global_years = _years_of(known_all_dates)
    min_start = min((str(rec.get("start") or "").replace("-", "") for rec in deadline_records.values() if rec.get("start")), default="")
    hint = (
        f"run `fazan deadline --from YYYY-MM-DD --days|--months|--years N --regime {'|'.join(REGIMES)} [--holidays ...]` "
        "and cite the saved calculation so calendar math is checked by program"
    )
    for number, unit in enumerate(units, 1):
        text = LINK.sub(r"\1", unit.text).replace("*", "")
        linked_deadlines = [deadline_records[lk["path"]] for lk in unit.links if lk["path"] in deadline_records]
        if linked_deadlines:
            targets: set[str] = set()
            context_dates = set(event_dates)
            rec_dates: set[str] = set()
            for rec in linked_deadlines:
                for key in ("deadline", "grace_day"):
                    if rec.get(key):
                        d_str = str(rec[key]).replace("-", "")
                        targets.add(d_str)
                        context_dates.add(d_str)
                        rec_dates.add(d_str)
                if s := rec.get("start"):
                    s_str = str(s).replace("-", "")
                    context_dates.add(s_str)
                    rec_dates.add(s_str)
                    if not rec.get("start_inclusive"):
                        try:
                            context_dates.add((date.fromisoformat(str(s)) + timedelta(days=1)).strftime("%Y%m%d"))
                        except ValueError:
                            pass
                for h in rec.get("holidays") or []:
                    context_dates.add(str(h).replace("-", ""))
            claimed, strong, weak = _dates_in_prose(text, default_years=_years_of(rec_dates) or global_years, prefer_dates=context_dates)
            if not claimed:
                continue
            # Explicit deadline assertions must match `deadline` or `grace_day` ONLY (never a start date, holiday, or other event).
            bad = sorted(strong - targets)
            expected = ", ".join(sorted({str(rec.get("deadline")) for rec in linked_deadlines if rec.get("deadline")}))
            if bad:
                problems.append(
                    (f"paragraph {number}", f"deadline date ({', '.join(_iso_date(d) for d in bad)}) does not match the linked `fazan deadline` calculation ({expected})")
                )
            else:
                # In a linked deadline paragraph whose prose mentions a deadline/period cue (or weak cue), warn on ANY unexplained date outside context_dates so no wrong deadline passes silently.
                unquoted = _QUOTED.sub(" ", text)
                extra_dates = (claimed - context_dates) if (_DEADLINE_CUE.search(unquoted) or _PERIOD_WORD_RE.search(unquoted)) else (weak - context_dates)
                odd = sorted(extra_dates)
                if odd:
                    warnings.append(
                        f"paragraph {number} mentions another date ({', '.join(_iso_date(d) for d in odd)}) alongside `fazan deadline` ({expected}): check that it does not contradict the calculated deadline"
                    )
            continue
        claimed, strong, weak = _dates_in_prose(text, default_years=global_years, prefer_dates=known_all_dates)
        if not claimed:
            continue
        asserted = strong | weak
        if _DEADLINE_CUE.search(text) and _PERIOD_CUE.search(text) and not (claimed & known_last_days):
            warnings.append(f"paragraph {number} appears to calculate a deadline ({', '.join(_iso_date(d) for d in sorted(claimed))}) without citing `fazan deadline`: {hint}")
        elif known_last_days and _DEADLINE_CUE.search(text):
            off = sorted((asserted - known_last_days - event_dates) | {d for d in (claimed - known_last_days - event_dates) if not min_start or d > min_start})
            if off and not (claimed & known_last_days):
                warnings.append(
                    f"paragraph {number} states a deadline date ({', '.join(_iso_date(d) for d in off)}) that does not match any cited `fazan deadline` calculation ({', '.join(_iso_date(d) for d in sorted(known_last_days))})"
                )
    for text in bare:
        clean = text.replace("*", "")
        claimed, strong, weak = _dates_in_prose(clean, default_years=global_years, prefer_dates=known_all_dates)
        if not claimed or not _DEADLINE_CUE.search(clean):
            continue
        asserted = strong | weak
        if _PERIOD_CUE.search(clean) and not (claimed & known_last_days):
            warnings.append(f"unquoted deadline claim ({', '.join(_iso_date(d) for d in sorted(claimed))}) has no `fazan deadline` citation: {hint}")
        elif known_last_days:
            off = sorted((asserted - known_last_days - event_dates) | {d for d in (claimed - known_last_days - event_dates) if not min_start or d > min_start})
            if off and not (claimed & known_last_days):
                warnings.append(
                    f"unquoted deadline claim ({', '.join(_iso_date(d) for d in off)}) does not match any cited `fazan deadline` calculation ({', '.join(_iso_date(d) for d in sorted(known_last_days))})"
                )
        elif asserted - event_dates:
            warnings.append(f"unquoted deadline claim ({', '.join(_iso_date(d) for d in sorted(asserted - event_dates))}) has no `fazan deadline` citation: {hint}")
    return problems, warnings
