"""The citations of law and of judgments in an ordinary text: a letter, a brief, a contract, the answer of a model.

It reads patterns and understands nothing: what it cannot resolve is handed back as such and never dropped. It asks no site."""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
from importlib import resources
import re
import tomllib
import unicodedata

from fazan.act import recognise


@dataclass(frozen=True)
class Act:
    """A law as the text names it."""

    start: int
    end: int
    words: str
    id: str = ""  # a number `recognise` knows, or "" when the name alone does not tell
    number: str = ""  # of a Spanish act: "Ley 29/1994", whose number in the BOE has to be looked up


@dataclass(frozen=True)
class Cited:
    """One provision of an act, or the act alone, as the text cites it."""

    start: int
    end: int
    words: str
    act: Act | None
    article: str = ""  # "9", "27 bis", "disposición transitoria segunda", "Annex III"
    paragraph: str = ""  # "1" of 9.1, 9(1) and § 9 Abs. 1
    guessed: bool = False  # the act is not named with the article: it is the one named before
    of: str = ""  # what the text calls an act that is not recognised: "Housing Act 1988", "CEDH"


@dataclass(frozen=True)
class Judgment:
    start: int
    end: int
    words: str
    command: tuple[str, ...] = ()  # of `fazan law`, () when no source of Fazan has this court
    beside: str = ""  # the words around it, which may hold the names of the parties and the day
    before: str = ""  # those before it


_BIS = r"(?:bis(?!\s(?:§+\s?|[Aa]rt\.?\s)?\d)|ter|qu[aá]ter|quinquies|sexies|septies|octies|nonies|decies|undecies|duodecies)"
# (not "12 bis 15", which is a range in German)
_ORD = r"(?:primer[ao]|segund[ao]|tercer[ao]|cuart[ao]|quint[ao]|sext[ao]|s[eé]ptim[ao]|octav[ao]|noven[ao]|d[eé]cim[ao](?:\s?\w+[ao]\b)?|decimo\w+|und[eé]cim[ao]|duod[eé]cim[ao]|vig[eé]sim[ao](?:\s\w+[ao]\b)?|[uú]nic[ao]|\d{1,2}\.?\s?[ªa]?)"
_NUMBER = (
    rf"(?:(?:L|R|D)\.?\s?)?\d{{1,4}}(?:\.\d{{3}}(?!\d))?(?:-\d{{1,3}}(?![\d/])){{0,2}}(?:[a-z]{{1,2}}(?![\w)]))?(?:[\s.]?{_BIS}\b)?"  # 9, 1.973, 5a, 27 bis, L. 221-18, L. 121-1-1
    r"(?:\.\d{1,2}(?![\d/]))?(?:\s?\(\w{1,5}\))*(?:\.?\s?[a-zñ]\)|\.?\d?[ºª°])?"  # .1, (1)(a), .c)
)
_ARTICLE = re.compile(
    rf"(?<!\w)(?:(?:[Aa]rt(?:[ií]culos?|icles?|icoli|icolo|igos?|ikeln?|s?\.|s)?|ART[IÍ]CULOS?|ARTICLES?|[Ss]ections?|[Ss]ects?\.|ss?\.)\s?(?={_NUMBER})|§§?\s?)"
    rf"(?P<list>{_NUMBER}(?:\s?(?:,|;|y|e|o|u|a|al|and|or|to|und|oder|bis|et|ou|à|–|-)\s?(?:§\s?|[Aa]rt\.\s)?{_NUMBER}(?!\s?(?:de\s\w+\sde\s\d{{4}}|días|days|Tag|euro|%|€)))*)"
)
_PROVISION = re.compile(rf"(?<!\w)(?P<kind>[Dd]isposici[oó]n(?:es)?\s(?:transitoria|adicional|final|derogatoria))\s(?P<which>{_ORD})", re.I)
_ANNEX = re.compile(r"(?<!\w)(?P<kind>Annexe?|Anexo|Anhang|Allegato|Bijlage)\s(?P<which>[IVXLC]{1,7}|\d{1,2})\b")
_ONE = re.compile(_NUMBER)
_GERMAN_PARAGRAPH = re.compile(r"\s?(?:Abs(?:atz|\.)?|\()\s?(\d{1,2})\)?")
# 30, apartado 5; Article 30, paragraph 5; apartado 5 del artículo 30.
_PARAGRAPH_AFTER = re.compile(r",?\s(?:en su\s)?(?:apartado|p[aá]rrafo|paragraph|para\.?|n[uú]mero|comma)\s(\d{1,2})\b")
_PARAGRAPH_BEFORE = re.compile(r"(?:apartado|paragraph|para\.?)\s(\d{1,2})\s(?:del?|of)\s(?:el\s|the\s)?$")

_SPANISH = re.compile(
    r"\b(?P<kind>Ley Org[aá]nica|Real Decreto[- ]?[Ll]ey|Real Decreto Legislativo|Real Decreto|Decreto Legislativo|Decreto[- ][Ll]ey|Decreto|Ley Foral|Ley|L\.?O\.?|R\.?D\.?-?L(?:ey)?\.?|R\.?D\.? ?Leg\.?|RDLeg|R\.?D\.?)"
    r"\s(?:n[ºo.]+\s)?(?P<number>\d{1,4}/(?:\d{4}|\d{2})(?!\d))", re.I)
_SPELLED = {"LO": "Ley Orgánica", "RDL": "Real Decreto-ley", "RDLEY": "Real Decreto-ley", "RDLEG": "Real Decreto Legislativo", "RD": "Real Decreto"}
_BODIES = r"(?:UE|EU|CE|EC|EG|CEE|EEC|EWG|Euratom|PESC|CFSP|JAI|JHA)"
_EU = re.compile(
    r"\b(?P<kind>Reglamento|Directiva|Decisi[oó]n|Regulations?|Directives?|Verordnung|Richtlinie|Beschluss|R[eè]glement|Regolamento|Direttiva|Decisione|Regulamento|Diretiva|Decisão|Verordening|Richtlijn)"
    rf"(?:\s(?:[Dd]elegad[oa]|[Dd]e [Ee]jecuci[oó]n|[Dd]elegated|[Ii]mplementing|d['’]exécution|[Dd]élégué))?(?P<body>\s?\({_BODIES}(?:,\s?\w+)?\))?\s?(?:n\.?\s?[º°o]?\.?\s?|[Nn]o\.?\s?|[Nn]r\.?\s?)?"
    rf"(?P<first>\d{{1,4}})/(?P<second>\d{{1,4}})(?P<tail>/{_BODIES})?\b")
_EU_KIND = {"re": "R", "ve": "R", "di": "L", "ri": "L", "de": "D", "be": "D"}
_ID = re.compile(r"\bBOE-A-\d{4}-\d+\b|\b3\d{4}[RLD]\d{4}\b")
_NO_CODE = r"(?!(?:AGB|AVB|AKB|ARB|VOB|BAG|BSG|BVerfG|BVerwG|OLG|OVG|LAG|LSG|LG|AG|VG|SG|FG|KG|ArbG|EuG)\b)"  # terms of a contract, and courts
_CODE = re.compile(rf"\s?(?:\w+\s)?{_NO_CODE}(?P<code>[A-ZÄÖÜ][A-Za-zÄÖÜäöüß]{{0,14}}(?:G|B|O|V|R)(?:\s(?:I{{1,3}}|IV|V|VI{{0,3}}|IX|XI{{0,2}}|XIV))?)\b")  # BGB, KSchG, SGB III: only behind a §
_ROMAN = {"I": 1, "V": 5, "X": 10}
# ... de Arrendamientos Urbanos (LAU); (en adelante, "la Ley"); (the "Directive")
_ALIAS = re.compile(r"\(\s?(?:(?:en adelante|en lo sucesivo|hereafter|hereinafter|im Folgenden|nachfolgend|ci-après|de ahora en adelante)[,:]?\s)?(?:(?:el|la|the|los|die|der|das|le)\s)?[\"“«„'‘]?(?P<name>[A-ZÁÉÍÓÚÄÖÜ][\w.áéíóúñÁÉÍÓÚÑ-]*(?:\s[\w.áéíóúñ-]+){0,4}?)[\"”»“'’]?\s?\)")
_SAME = re.compile(r"\s?,?\s?(?:de|del|of|der|des|dieser|dieses)\s?(?:la|el|the|that|this)?\s?(?:mism[ao]|citad[ao]|dich[ao]|referid[ao]|same|said|genannten)?\s?(?:ley|norma|texto|c[oó]digo|reglamento|directiva|act|regulation|directive|law|gesetz(?:es)?|verordnung|richtlinie)?", re.I)
# "la Ley" is the act named before. "la Ley de Costas", "the Act of 1988" and "du Code civil" name another one.
_ACT_WORD = r"(?:Ley|C[oó]digo|Reglamento|Decreto|Directiva|Estatuto|Norma|Act|Code|Law|Regulations?|Directive|Statute|Order|Rules|Loi|R[eè]glement|Gesetz(?:es)?|Verordnung|Richtlinie|Legge|Codice|Wet|Wetboek)"
_MORE_NAME = r"\s(?:\d|del?\s|du\s|des?\s|of\s|sobre\s|relativ|f[uü]r\s|[uü]ber\s|zu[rm]?\s|sul|(?:civile?|p[eé]na[l]e?|g[eé]n[eé]ral)\b|(?:Org[aá]nica|General|Hipotecaria|Concursal|Foral|Reguladora|B[aá]sica|Electoral|Tributaria|Presupuestaria|Municipal|Auton[oó]mica|Europe[ao]|Nacional|Estatal|Civile?|Penale?|P[eé]nal|Mercantil|Procesal|Notarial|Administrativ[oa]|Forestal|Sanitari[oa])\b)"  # no other capital: nouns in German, and "of the Regulation Member States shall"
_ENDS = re.compile(r"[;:]|[.!?]\s+(?=[A-ZÁÉÍÓÚÄÖÜ¿«\"“])|\n\s*\n")
_LINK = 220  # characters between an article and its act: "del texto refundido de la Ley General para la Defensa de ..., aprobado por el"


def plain(text: str) -> str:
    """Small letters without accents, of the same length, so that a place in it is a place in the text."""
    out = []
    for letter in text:
        base = unicodedata.normalize("NFD", letter)[0].lower()
        out.append(base if len(base) == 1 else letter)
    return "".join(out)


@lru_cache(maxsize=1)
def short_names() -> dict[str, str]:
    """Each name by which people cite a law -> its number."""
    table = tomllib.loads(resources.files("fazan").joinpath("registry/short_names.toml").read_text(encoding="utf-8"))
    return {name: number for number, names in table.items() for name in names}


def _is_short(name: str) -> bool:
    """Whether only its capitals tell a name from a word: LAU, CC, ET, CRA."""
    return len(name.split()) == 1 and sum(c.isupper() for c in name) > 1


def celex(kind: str, first: str, second: str) -> str:
    """The number of an EU act by its citation: the year stands first in directives and, since 2015, in all others."""
    a, b = int(first), int(second)
    year_first = len(first) == 4 and 1950 <= a <= 2100 or len(first) == 2 and a > 50 and len(second) != 4
    if len(first) == 4 == len(second) and 1950 <= b <= 2014 and not 2015 <= a <= 2100:
        year_first = False
    year, number = (a, b) if year_first else (b, a)
    year += 1900 if 50 < year < 100 else 2000 if year < 50 else 0
    return f"3{year}{kind}{number:04d}"


def _full_year(name: str) -> str:
    """"Ley 29/1994" for "Ley 29/94"."""
    return re.sub(r"(\d/)(\d\d)(?!\d)", lambda m: f"{m[1]}{'19' if int(m[2]) > 50 else '20'}{m[2]}", name)


def acts(text: str, known: dict[str, str] | None = None) -> list[Act]:
    """Every law that the text names, in order. known: names the reader explained -> number of the act."""
    found: list[Act] = []
    taken: list[tuple[int, int]] = []

    def add(act: Act) -> None:
        if not any(a < act.end and act.start < b for a, b in taken):
            taken.append((act.start, act.end))
            found.append(act)

    for m in _ID.finditer(text):
        add(Act(m.start(), m.end(), m[0], m[0]))
    for m in _EU.finditer(text):
        if m["body"] or m["tail"] or len(m["first"]) == 4 or m["kind"][0] in "DRV" and m["kind"][-1] in "esng" and m["kind"] not in ("Reglamento", "Decisión"):
            add(Act(m.start(), m.end(), m[0], celex(_EU_KIND[plain(m["kind"])[:2]], m["first"], m["second"])))
    for m in _SPANISH.finditer(text):
        kind = _SPELLED.get(re.sub(r"[. -]", "", m["kind"]).upper(), m["kind"])
        called = plain(_full_year(f"{kind} {m['number']}"))
        said = next((to for name, to in (known or {}).items() if re.match(rf"{re.escape(called)}(?!\d)", plain(_full_year(name)))), "")  # two regions count a law each of this number
        add(Act(m.start(), m.end(), m[0], said, "" if said else f"{kind} {m['number']}"))
    names = {**short_names(), **(known or {})}
    for act in sorted(found, key=lambda a: a.start):  # what the text itself calls a law, for the rest of the text
        stop = _ENDS.search(text, act.end)
        beside = text[act.end : min(act.end + 260, stop.start() if stop else len(text))]
        later = min((a.start for a in found if a.start > act.start), default=len(text))
        if (m := re.match(r",\s(?P<name>[A-ZÁÉÍÓÚÄÖÜ][\w-]{1,9})\s?\)", beside)) and _is_short(m["name"]) and text.rfind("(", 0, act.start) > text.rfind(")", 0, act.start):
            names.setdefault(m["name"], act.id or f"={act.number}")  # "(aprobada por el Real Decreto 6/2015, LTSV)"
        for m in list(_ALIAS.finditer(beside))[:1]:
            if act.end + m.start() < later and not re.fullmatch(rf"{_BODIES}|BOE.*|DOUE.*|OJ.*|DO .*", m["name"]) and not _ARTICLE.match(m["name"]):
                names[m["name"]] = act.id or f"={act.number}"
    low = plain(text)
    for name in sorted(names, key=len, reverse=True):
        exact = _is_short(name)
        for m in re.finditer(rf"(?<![\w/(]){re.escape(name if exact else plain(name))}(?![\w/])" if name != "CE" else r"(?<![\w/(])CE(?![\w/)])", text if exact else low):
            if re.fullmatch(rf"(?:(?:la|el|the|das|der|die|le)\s)?{_ACT_WORD}", name, re.I) and re.match(_MORE_NAME, text[m.end() : m.end() + 12]):
                continue
            to = names[name]
            add(Act(m.start(), m.end(), text[m.start() : m.end()], "" if to.startswith("=") else to, to[1:] if to.startswith("=") else ""))
    for m in re.finditer(r"§", text):
        ends = _ARTICLE.match(text, m.start())
        if not ends:
            continue
        rest = re.match(r"(?:\s?(?:Abs(?:atz|\.)?|S(?:atz|\.)|Nr\.?|Nummer|Buchst(?:abe|\.)|lit\.?|Halbsatz|HS|Alt\.?|Var\.?|\d+[a-z]?|[a-z]\)?|und|bis|,|ff?\.|i\.\s?V\.\s?m\.)){0,12}", text[ends.end() :])
        at = ends.end() + (rest.end() if rest else 0)
        if (code := re.compile(r"\s?(?:des\s|der\s)?").match(text, at)) and (named := _CODE.match(text, code.end())):
            add(Act(named.start("code"), named.end("code"), named["code"], f"de/{_slug(named['code'])}"))
    return sorted(found, key=lambda a: a.start)


def _slug(code: str) -> str:
    """The name of a German act in the address of its official text: SGB III is sgb_3."""
    word, _, roman = code.partition(" ")
    if not roman:
        return word.lower().replace("ä", "a").replace("ö", "o").replace("ü", "u")
    values = [_ROMAN[c] for c in roman]
    return f"{word.lower()}_{sum(-v if v < max(values[i:]) else v for i, v in enumerate(values))}"


def _split(one: str, german: bool) -> tuple[str, str]:
    """(article, paragraph) of "9.1", "9(1)(a)", "27.bis", "1.973", "1964.2", "L. 221-18"."""
    one = one.strip().rstrip(".")
    m = re.match(rf"(?P<letter>(?:[LRD]\.?\s?)?)(?P<main>\d{{1,4}}(?:\.\d{{3}}(?!\d))?(?:-\d{{1,3}}){{0,2}}(?:[a-z]{{1,2}}(?![\w)]))?)(?:[\s.]?(?P<bis>{_BIS})\b)?(?:\.(?P<dot>\d{{1,2}}))?(?:\s?\((?P<paren>\d{{1,2}})\))?", one)
    if not m:
        return one, ""
    main = m["main"].replace(".", "") if re.fullmatch(r"\d\.\d{3}", m["main"]) else m["main"]
    letter = re.sub(r"[.\s]", "", m["letter"])
    return (f"{letter}. " if letter else "") + main + (f" {m['bis']}" if m["bis"] else ""), m["dot"] or m["paren"] or ""


def _provisions(text: str) -> list[tuple[int, int, list[tuple[str, str]]]]:
    """(start, end, [(article, paragraph)]) of every place where the text names provisions."""
    out: list[tuple[int, int, list[tuple[str, str]]]] = []
    for m in _ARTICLE.finditer(text):
        german = text[m.start()] == "§"
        # "27 bis 1" is paragraph 1 of article 27 bis: a range goes up.
        counted = re.sub(r"\b(\d+) bis (\d+)\b", lambda x: f"{x[1]} bis.{x[2]}" if int(x[2]) <= int(x[1]) else x[0], m["list"])
        listed = [_split(x[0], german) for x in _ONE.finditer(counted)]
        end = m.end()
        if len(listed) == 1 and not listed[0][1]:
            after = (_GERMAN_PARAGRAPH if german or re.match(r"Art", m[0]) and re.match(r"\s?Abs", text[end : end + 5]) else _PARAGRAPH_AFTER).match(text, end)
            before = _PARAGRAPH_BEFORE.search(text[max(0, m.start() - 40) : m.start()])
            if after:
                listed, end = [(listed[0][0], after[1])], after.end()
            elif before:
                listed = [(listed[0][0], before[1])]
        out.append((m.start(), end, list(dict.fromkeys(listed))))
    for m in [*_PROVISION.finditer(text), *_ANNEX.finditer(text)]:
        out.append((m.start(), m.end(), [(f"{m['kind']} {m['which']}".strip(), "")]))
    return sorted(out)


# "el artículo 8 del Convenio", "section 21 of the Housing Act 1988", "l'article 1240 du Code civil", "artículo 101 del TFUE": of something that is no act
# recognised here, so not of the act named before either.
_ANOTHER = re.compile(
    r"(?:[\w.()ºª]{0,6},?)(?:\s?(?:Satz|S\.|Nr\.|Buchst\.|lit\.)\s?\w{1,3}){0,3}\s(?:del?|du|of|des|der|della|van)(?:\s(?:la|el|los|las|the|this|het|de)|\s?l['’])?\s?(?P<of>"
    r"(?:(?:Convenio|Convention|Konvention|Tratado|Trait[eé]|Treaty|Carta|Charte|Charter|Protocolo?|Pacto|Covenant|Acuerdo|Agreement|Contrato|Contract|Vertrags?|convenio|contrato|contract|agreement|Estatutos|estatutos|Constituci[oó]n|Constitution)\b"
    rf"|{_ACT_WORD}{_MORE_NAME}|(?:[A-ZÁÉÍÓÚÄÖÜ][\w&'’-]*\s(?:(?:and|of|the|for)\s|\([A-Z][\w\s]{{2,30}}\)\s)*){{1,8}}{_ACT_WORD}\b|(?=\w*[A-Z]\w*[A-Z])[A-Z]\w{{1,9}}\b))"
)
# What can stand between the name of an act and its number: "de la Ley de Costas (Ley 22/1988", "del texto refundido ..., aprobado por el Real Decreto ...".
_SAME_ACT = re.compile(r"[\s,(\[–-]*(?:(?:the|la|el|le|die|das)\s)?|.*\b(?:aprobad|promulgad|refundid|approuvé|approv|enacted|erlassen|in der Fassung).*", re.S)
_AND = re.compile(r"\s(?:y|e|and|und|et)\s(?:(?:el|la|le|the|das|die|der)\s|l['’])?")


def _title_end(text: str, another: re.Match[str], stop: int) -> int:
    """Where the name of an act that is not recognised ends: "Code de la consommation", "Housing Act 1988"."""
    small = r"(?:de|del|la|los|las|du|des|of|the|sobre|f[uü]r|[uü]ber)(?=\s[\w'’]+)|(?:y|e|and|et|und)(?=\s(?!(?:la|el|the|le|les|die|der|das)\b)[\w'’]+)"
    more = re.match(rf"(?:l[ao]s?\s|l['’])?[\w'’-]*(?:\s(?:\d{{4}}\b|{small}|[A-ZÁÉÍÓÚÄÖÜ][\w'’-]*|(?<=\bde )\w+|(?<=\bla )\w+|civile?|p[eé]nal[e]?))*", text[another.end() : max(another.end(), min(another.end() + 90, stop))])
    name = re.sub(r"(?:\s(?:y|e|and|et|und|de|del|la|los|las|du|des|of|the))+\s*$", "", text[another.start("of") : another.end() + more.end()])
    return another.start("of") + len(name.rstrip())


def laws(text: str, known: dict[str, str] | None = None) -> list[Cited]:
    """Every provision the text cites, with its act, and every act that it names without a provision."""
    named = acts(text, known)
    places = [p for p in _provisions(text) if not any(a.start <= p[0] < a.end for a in named)]
    out: list[Cited] = []
    for n, (start, end, listed) in enumerate(places):
        following = places[n + 1][0] if n + 1 < len(places) else len(text)
        stop = _ENDS.search(text, end)
        reach = min(end + _LINK, stop.start() if stop else len(text))
        after = next((a for a in named if end <= a.start < reach), None)
        if after and following < after.start and not re.fullmatch(r"[\s,]*(?:y|e|o|and|or|und|et)?(?:\s(?:el|la|the|del?|of))*\s*", text[end:following]):
            after = None  # "article 5 says so, and article 9 of Act B": B is the act of 9 only
        another = _ANOTHER.match(text, end)
        title = _title_end(text, another, next((a.start for a in named if a.start >= another.start("of")), len(text))) if another else end
        if after and (_AND.fullmatch(text, end, after.start) or another and another.end() <= after.start and not _SAME_ACT.fullmatch(text, title, after.start)):
            after = None  # "article 6 and the GDPR"; "l'article 1240 du Code civil, contrairement au RGPD"
        block = text.rfind("\n\n", 0, start) + 1
        before = next((a for a in reversed(named) if a.end <= start and a.start >= block and not _ENDS.search(text, a.end, start)), None)
        # "LAU, art. 9" and "Ley 29/1994 (art. 9)": the act stands just before, and nothing but signs is between
        close = before if before and re.fullmatch(r"[\s,()]*(?:en su|in its|, its)?\s*", text[before.end : start]) else None
        if close and after and (re.match(r"[\s)]*[,.;]", text[end:after.start] or ",") or after.end <= following < len(text) and re.fullmatch(r"[\s,()]*", text[after.end : following])):
            after = None  # "GDPR Article 6 and, in part, Directive B Article 9": each act stands before its article
        act, guessed = after or close, False
        if not act and not another:
            act, guessed = next((a for a in reversed(named) if a.end <= start), None), True
            # "artículo 21.1 de la LAU y 1554 del Código Civil ... (artículo 21.3)": in one paragraph the same article is one of the same act.
            # Not where the act named last stands without an article: "artículo 14 de la Constitución. La Ley 39/2015 dice ... (artículo 14.2)".
            if listed and any(c.act is act for c in out if c.article):
                act = next((c.act for c in reversed(out) if c.act and not c.guessed and c.article == listed[0][0] and "\n\n" not in text[c.end : start]), act)
        last = act.end if after and act else end
        out += [Cited(start, max(end, last), " ".join(text[start : max(end, last)].split()), act, article, paragraph, guessed, " ".join(text[another.start("of") : title].split()) if another and not act else "") for article, paragraph in listed]
    seen = {(c.act.id or c.act.number) for c in out if c.act}
    for act in named:
        if (act.id or act.number) not in seen:
            seen.add(act.id or act.number)
            out.append(Cited(act.start, act.end, act.words, act))
    return sorted(out, key=lambda c: (c.start, c.article))


_COURTS: tuple[tuple[re.Pattern[str], tuple[str, ...] | None], ...] = (  # None: read below
    (re.compile(r"\bS?STC\s(?:n[ºo.]+\s)?(?P<no>\d{1,3}/\d{4})"), ("es", "tc", "text", "STC {no}")),
    (re.compile(r"\bATC\s(?P<no>\d{1,3}/\d{4})"), ("es", "tc", "text", "ATC {no}")),
    (re.compile(r"\bECLI:EU:[CTF]:\d{4}:\d+"), ("eu", "text", "{all}")),
    (re.compile(r"\bECLI:NL:[A-Z]+:\d{4}:[A-Z0-9]+"), ("nl-courts", "text", "{all}")),
    (re.compile(r"\bECLI:AT:[A-Z0-9]+:\d{4}:[A-Z0-9.]+"), ("at-courts", "text", "{all}")),
    (re.compile(r"\bECLI:DE:[A-Z0-9]+:\d{4}:[A-Z0-9.]+"), ("de-courts", "text", "{all}")),
    (re.compile(r"\bECLI:BE:[A-Z0-9]+:\d{4}:[A-Z0-9.]+"), ("courts", "text", "be", "{all}")),
    (re.compile(r"\bECLI:FR:[A-Z0-9]+:\d{4}:[A-Z0-9.]+"), ("fr-courts", "text", "{all}")),
    (re.compile(r"\bECLI:CE:ECHR:\d{4}:[A-Z0-9]+"), ("hudoc", "text", "{all}")),
    (re.compile(r"\bECLI:ES:TC:\d{4}:\d+"), ("es", "tc", "text", "{all}")),
    (re.compile(r"\b(?P<court>[CTF])[-‑–](?P<no>\d{1,4})/(?P<year>\d{2})(?:\s?P(?:PU)?)?\b"), None),
    (re.compile(r"\b(?P<vol>\d{1,3})\sU\.\s?S\.\s(?P<page>\d{1,4})\b"), ("us-courts", "text", "{vol} U.S. {page}")),
    (re.compile(r"\b(?P<vol>\d{1,4})\s(?P<rep>F\.(?:\s?(?:2d|3d|4th))?|F\.\s?Supp\.(?:\s?(?:2d|3d))?|[A-Z][\w.]{0,8}\.(?:\s?App\.)?(?:\s?(?:2d|3d|4th|5th))|N\.Y\.|Cal\.|Ill\.|Mass\.|Pa\.|S\.\s?Ct\.)\s(?P<page>\d{1,4})\b"), ("us-cases", "text", "{vol} {rep} {page}")),
    (re.compile(r"\[(?P<year>\d{4})\]\s(?P<court>IESC|IECA|IEHC|IESCDET)\s(?P<no>\d{1,4})\b"), ("courts", "text", "ie", "[{year}] {court} {no}")),
    (re.compile(r"\[(?P<year>\d{4})\]\s(?P<court>HKCFA|HKCA|HKCFI|HKDC)\s(?P<no>\d{1,4})\b"), ("courts", "text", "hk", "[{year}] {court} {no}")),
    (re.compile(r"\[(?P<year>\d{4})\]\s(?P<court>UKUT|EAT|UKFTT)\s(?P<no>\d{1,4})(?:\s\((?P<part>\w+)\))?"), ("uk-tribunals", "text", "{all}")),
    (re.compile(r"\b(?:BGH|BAG|BVerwG|BSG|BFH|BVerfG)\b[^;\n]{0,80}?\b(?P<no>(?:[IVX]+|\d{1,2})\s?[A-Z][A-Za-z]{0,4}(?:\s\([A-Za-z]+\))?\s\d{1,5}/\d{2})\b"), ("de-courts", "text", "{no}")),
    (re.compile(r"\bcorte costituzionale\b[^.;\n]{0,40}?\b(?P<no>\d{1,3}/\d{4})\b", re.I), ("const-courts", "text", "it", "{no}")),
    # No source of Fazan may be asked for these, or none has them: told as not checked.
    (re.compile(r"\b(?:S?STS|ATS|S?SAP|S?TSJ\w*|S?STSJ\w*|SJPI|SJM|SJS|SAN)\b(?:\s(?:de|del?)\s[A-ZÁÉ]\w+)?,?\s(?:n[ºo.]+\s|n[uú]m\.?\s)?(?P<no>\d{1,5}/\d{4})"), ()),
    (re.compile(r"\bECLI:ES:(?!TC)[A-Z]+:\d{4}:\w+"), ()),
    (re.compile(r"\[(?P<year>\d{4})\]\s(?:UKSC|UKHL|UKPC|EWCA\s(?:Civ|Crim)|EWHC|CSIH|CSOH|NICA|HCA|FCA|SCC|ONCA|NZSC|SGCA)\s\d{1,5}(?:\s\(\w+\))?"), ()),
    (re.compile(r"\b\d{4}\s(?:WL|U\.S\.\s(?:Dist|App)\.\sLEXIS)\s\d{4,9}\b"), ()),
)
_APPLICATION = re.compile(r"\b(?:applications?|appl?\.|demandas?|requ[eê]tes?|Beschwerden?|Individualbeschwerde)\s?(?:[Nn]os?\.?|n[úu]ms?\.|n[º°]s?\.?|Nr\.)?\s?(?P<no>\d{2,6}/\d{2})\b", re.I)


# "la sentencia 182/2021, de 26 de octubre, el Tribunal Constitucional ...": the number says nothing of the court, so the one named with it does.
_COURT = r"(?:(?P<tc>Tribunal Constitucional|TC)|Tribunal Supremo|TS|Audiencia (?:Provincial|Nacional)|Tribunal Superior|TSJ\w*|Juzgado|Tribunal General|Tribunal de Justicia)\b"
_COURT_NAMED = re.compile(rf"\b{_COURT}")
_SENTENCIA = re.compile(
    rf"\b(?:sentencias?|autos?)\s(?:(?:del|de la|de)\s(?P<court>{_COURT})(?:\s(?:de|del)(?:\s(?:Justicia|[A-ZÁÉÍÓÚ]\w+|la|las|los|de|del|y)){{1,6}})?(?:,?\s\(?(?:Sala|Pleno|Secci[oó]n)\b[^\d;.:\n]{{0,40}})?,?\s)?(?:n[ºo.]+\s|n[uú]m(?:ero|\.)?\s)?(?P<no>\d{{1,5}}/\d{{4}})", re.I)
_OF_COURT = re.compile(rf"(?:,?\sde \d{{1,2}} de \w+(?: de \d{{4}})?)?,?\s\(?(?:del?\s|de la\s|el\s|la\s)?{_COURT}")
# A case of the European Court of Human Rights by its name: "López Ribalda y otros contra España".
_STATES = {  # English name, as the Court writes it -> how other languages call it
    "Albania": "", "Andorra": "", "Armenia": "", "Austria": "Österreich|Autriche", "Azerbaijan": "Azerbaiyán", "Belgium": "Bélgica|Belgien|Belgique", "Bosnia and Herzegovina": "Bosnia y Herzegovina", "Bulgaria": "Bulgarien|Bulgarie",
    "Croatia": "Croacia|Kroatien|Croatie", "Cyprus": "Chipre|Zypern|Chypre", "the Czech Republic": "Czech Republic|República Checa|Tschechien", "Denmark": "Dinamarca|Dänemark|Danemark", "Estonia": "Estland", "Finland": "Finlandia|Finnland|Finlande",
    "France": "Francia|Frankreich", "Georgia": "Georgien", "Germany": "Alemania|Deutschland|Allemagne", "Greece": "Grecia|Griechenland|Grèce", "Hungary": "Hungría|Ungarn|Hongrie", "Iceland": "Islandia|Island", "Ireland": "Irlanda|Irland|Irlande",
    "Italy": "Italia|Italien|Italie", "Latvia": "Letonia|Lettland|Lettonie", "Lithuania": "Lituania|Litauen|Lituanie", "Luxembourg": "Luxemburgo|Luxemburg", "Malta": "", "Moldova": "Moldavia", "Montenegro": "", "the Netherlands": "Netherlands|Países Bajos|Niederlande|Pays-Bas",
    "North Macedonia": "Macedonia del Norte|the former Yugoslav Republic of Macedonia|Nordmazedonien|Macédoine du Nord", "Norway": "Noruega|Norwegen|Norvège", "Poland": "Polonia|Polen|Pologne", "Portugal": "", "Romania": "Rumanía|Rumania|Rumänien|Roumanie", "Russia": "Rusia|Russland|Russie", "San Marino": "", "Serbia": "Serbien|Serbie",
    "Slovakia": "Eslovaquia|Slowakei", "Slovenia": "Eslovenia|Slowenien", "Spain": "España|Spanien|Espagne", "Sweden": "Suecia|Schweden|Suède", "Switzerland": "Suiza|Schweiz|Suisse", "Turkey": "Türkiye|Turquía|Türkei|Turquie", "Ukraine": "Ucrania",
    "the United Kingdom": "United Kingdom|Reino Unido|Vereinigtes Königreich|Royaume-Uni",
}
_STATE = {word: english for english, others in _STATES.items() for word in [english.removeprefix("the "), *filter(None, others.split("|"))]}
_CAPITAL = "[A-ZÁÉÍÓÚÑÇÖÜŠŽČĆĂÂÎȘȚ]"
_NAME = rf"(?:(?:{_CAPITAL}\.)+|(?:Mr|Mrs|Dr|St|Ltd|Inc|Co|Corp|S\.A)\.|{_CAPITAL}[\w'’-]*(?:\.\w[\w'’-]*)*)"  # a full stop ends a sentence, but for initials
_STRASBOURG = re.compile(
    rf"(?P<who>{_NAME}(?:(?:(?<=[A-Z.]),)?\s(?:{_NAME}|de|del|la|van|von|der|and|y|e|et|und)){{0,9}}?)(?:\s(?:and|y|et|und)\s(?:[Oo]thers|[Oo]tr[oa]s|[Aa]utres|[Aa]ndere))?\s(?:v\.|vs\.?|c\.|contra|contre|gegen)\s(?:the\s|el\s|la\s|los\s|les?\s|l['’]|die\s)?(?P<state>{'|'.join(sorted(_STATE, key=len, reverse=True))})\b"
)
# What stands before the name: "En la STEDH López Ribalda", "See ECtHR, Handyside", "In Case Handyside".
_BEFORE_NAME = re.compile(
    r"(?:.*\b(?:S?TEDH|ECtHR|ECHR|EGMR|CEDH|CEDU),?|(?:(?:La|El|The|la|el|the)\s)?(?:Sentencia|Case|Asunto|Caso|Arr[eê]t|Affaire|Urteil|Judgment|Court|Gran Sala)(?:\s(?:de|del|of|in))?|See|In|And|En|Y(?=\s[A-ZÁÉÍÓÚ]\w)|As|Como|Vgl\.?|Siehe|Voir|Dans)\s+(?=\S)")
_HUMAN_RIGHTS = re.compile(r"Derechos Humanos|Human Rights|TEDH|ECHR|ECtHR|EGMR|CEDH|CEDU|Menschenrecht|droits de l['’]homme|Estrasburgo|Stra[sß]+b(?:ur|our)g|Convenio Europeo", re.I)


def state_names(english: str) -> list[str]:
    """How a state can be written in the name of a case, in small letters without accents."""
    return [plain(word) for word in [english.removeprefix("the "), *filter(None, _STATES.get(english, "").split("|"))]]


def judgments(text: str) -> list[Judgment]:
    """Every decision of a court that the text names by a number, with the command that asks for it."""
    out: list[Judgment] = []

    def add(m: re.Match[str], command: tuple[str, ...]) -> None:
        if not any(j.start < m.end() and m.start() < j.end for j in out):
            top = max(0, text.rfind("\n\n", 0, m.start()) + 2, m.start() - 160)
            above = text[top : m.start()].partition(" ")[2] if top == m.start() - 160 else text[top : m.start()]  # no half word
            below = text[m.end() : m.end() + 240].partition("\n\n")[0]
            out.append(Judgment(m.start(), m.end(), " ".join(m[0].split()), command, " ".join(f"{above}{m[0]}{below}".split()), " ".join(above[-120:].split())))

    for pattern, command in _COURTS:
        for m in pattern.finditer(text):
            part = {"all": m[0], **{k: v or "" for k, v in m.groupdict().items()}}
            if command is None:
                year = int(part["year"])
                kind = {"C": "CJ", "T": "TJ", "F": "FJ"}[part["court"]]
                add(m, ("eu", "text", f"6{year + (1900 if year > 50 else 2000)}{kind}{int(part['no']):04d}"))
            else:
                add(m, tuple(re.sub(r"\s+", " ", word.format(**part)) for word in command))
    for m in _APPLICATION.finditer(text):
        add(m, ("hudoc", "search", f'appno:"{m["no"]}"', "--limit", "10"))
    for m in _SENTENCIA.finditer(text):
        court = m if m["court"] else _OF_COURT.match(text, m.end())  # "la sentencia 182/2021, de 26 de octubre, del Tribunal Constitucional"
        if not court:  # the one named before in the sentence, or else the nearest
            top, end = text.rfind("\n\n", 0, m.start()) + 1, (text + "\n\n").find("\n\n", m.end())
            named = list(_COURT_NAMED.finditer(text, max(top, m.start() - 200), min(end, m.end() + 200)))
            same = [c for c in named if c.end() <= m.start() and not _ENDS.search(text, c.end(), m.start())]
            court = same[-1] if same else min(named, key=lambda c: c.start() - m.end() if c.start() >= m.end() else m.start() - c.end() + 20, default=None)
        add(m, ("es", "tc", "text", f"{'ATC' if m[0][:1] in 'aA' else 'STC'} {m['no']}") if court and court["tc"] else ())
    for m in _STRASBOURG.finditer(text):
        block = text[text.rfind("\n\n", 0, m.start()) + 1 : (text + "\n\n").find("\n\n", m.end())]
        beside = text[max(0, m.start() - 90) : m.end() + 90]
        if _HUMAN_RIGHTS.search(block) and not any(re.search(r"\d{2,6}/\d{2}\b", beside) and j.command[:1] == ("hudoc",) and abs(j.start - m.start()) < 120 for j in out):
            who = m["who"]
            while before := _BEFORE_NAME.match(who):
                who = who[before.end() :]
            if not re.search(r"[^\W\d_]{3}", re.sub(r"\bund\b", "", who)):  # "A, B y C contra Irlanda": the Court writes its cases in English
                who = re.sub(r"\s(?:y|e|et|und)\s", " and ", who)
            add(m, ("hudoc", "search", f"{who} v. {_STATE[m['state']]}", "--limit", "10"))
    return sorted(out, key=lambda j: j.start)


def with_act(cited: Cited, number: str) -> Cited:
    """The same citation, with the number that a search found for its act."""
    return replace(cited, act=replace(cited.act, id=number)) if cited.act else cited


def known_names(given: list[str]) -> dict[str, str]:
    """{"the Act": "ukpga/1988/50"} of `the Act=ukpga/1988/50`, as the reader explains a name."""
    out = {}
    for word in given:
        name, _, number = word.rpartition("=")
        act = recognise(number.strip())
        if not name.strip() or not act:
            raise ValueError(f"{word!r}: write the name as the text has it, = and the number of the law, such as 'the Housing Act=ukpga/1988/50'")
        out[name.strip()] = act.id
    return out
