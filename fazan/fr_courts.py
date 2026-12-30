"""Decisions of the French administrative courts (Conseil d'État, cours administratives d'appel, tribunaux administratifs), from the
open data of the Conseil d'État: `fazan law fr-courts search|text`.

The addresses are those of the site's own search page. Nobody documents them, so an answer of another shape than expected is a failure,
never "not found". A plain search joins words with "or", so this command asks for each word. The text is saved as it came, with
the names already replaced by the court, and with what the terms ask for: number, court, formation, date, source and day of loading.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import re
from typing import Any
import unicodedata
from urllib.parse import quote, unquote

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, parse_json, safe_filename

TOOL = "law"
SITE = "https://opendata.justice-administrative.fr"
API = f"{SITE}/recherche/api"
PAGE = f"{SITE}/recherche/shareFile/"  # for people
CREDIT = "Conseil d'État, base Données ouvertes (Open Data) de la justice administrative (https://opendata.justice-administrative.fr), Licence Ouverte 2.0"
APPEAL = {"CAA33": "Bordeaux", "CAA59": "Douai", "CAA69": "Lyon", "CAA13": "Marseille", "CAA54": "Nancy", "CAA44": "Nantes", "CAA75": "Paris", "CAA31": "Toulouse", "CAA78": "Versailles"}
TRIBUNALS = {
    "TA80": "Amiens", "TA20": "Bastia", "TA25": "Besançon", "TA33": "Bordeaux", "TA14": "Caen", "TA95": "Cergy-Pontoise", "TA51": "Châlons-en-Champagne", "TA63": "Clermont-Ferrand", "TA21": "Dijon",
    "TA38": "Grenoble", "TA105": "Guadeloupe", "TA106": "Guyane", "TA59": "Lille", "TA87": "Limoges", "TA69": "Lyon", "TA13": "Marseille", "TA102": "Martinique", "TA107": "Mayotte", "TA77": "Melun",
    "TA34": "Montpellier", "TA93": "Montreuil", "TA54": "Nancy", "TA44": "Nantes", "TA06": "Nice", "TA30": "Nîmes", "TA104": "Nouvelle-Calédonie", "TA45": "Orléans", "TA75": "Paris", "TA64": "Pau",
    "TA86": "Poitiers", "TA103": "Polynésie française", "TA35": "Rennes", "TA101": "Réunion", "TA76": "Rouen", "TA109": "Saint-Barthélemy", "TA108": "Saint-Martin", "TA67": "Strasbourg", "TA83": "Toulon",
    "TA31": "Toulouse", "TA78": "Versailles",
}
_GROUPS = {"CE": "CE", "CAA": ",".join(APPEAL), "TA": ",".join(TRIBUNALS)}
WEIGHT = {"A": "A: published in the Recueil Lebon", "B": "B: mentioned in the tables of the Recueil Lebon"}
_COURT = r"CE|CAA\d{2}|TA\d{2,3}"
_DOCUMENT = r"[A-Z]{2,6}_[A-Z0-9-]+_\d{8}"
ADDRESS = rf"opendata\.justice-administrative\.fr/recherche/(?:shareFile|api/elastic/decisions)/((?:{_COURT})/{_DOCUMENT})\b"
ECLI = r"ECLI:FR:(?:CE|CAA|TA)[A-Z0-9]*:\d{4}:[A-Z0-9]+\.\d{8}"
APPEAL_NUMBER = r"\d{2}(?:BX|DA|LY|MA|NC|NT|PA|TL|VE)\d{5}"
_NUMBER = re.compile(rf"{APPEAL_NUMBER}|\d{{5,8}}", re.I)
MOST = 1000  # decisions read for one number
SCOPE = (
    "The site holds the Conseil d'État from 30 September 2021, the appeal courts from 31 March 2022 and the tribunals from 30 June 2022, as they are put online. "
    "Older decisions of interest are on ArianeWeb (https://www.conseil-etat.fr/arianeweb/). The ordinary courts, such as the Cour de cassation, are not in it: `fazan law fr-judicial` reads those"
)


@dataclass(frozen=True)
class Decision:
    """A decision as the site records it."""

    document: str  # "DCE_467982_20251024": kind of decision and court, number, day
    code: str  # of the court: "CE", "CAA59", "TA76"
    court: str
    number: str
    day: str  # YYYY-MM-DD
    ecli: str
    kind: str
    formation: str
    weight: str
    changed: str  # last change on the site
    text: str

    @property
    def id(self) -> str:
        """The number alone is no identity: each tribunal counts from 1, and one case can have an order and a decision."""
        return f"{self.code}/{self.document}"

    @property
    def title(self) -> str:
        return f"{self.court}, n° {self.number}, {self.day}"


def _said(value: Any) -> str:
    """A field of the record. The site writes the word "undefined" for a field without a value."""
    text = " ".join(str(value or "").split())
    return "" if text == "undefined" else text


def _decision(hit: Any) -> Decision:
    """Raises when the record has not the form known."""
    r = hit["_source"]
    code, name = _said(r["Code_Juridiction"]), _said(r["Nom_Juridiction"])
    found = Decision(
        document=re.fullmatch(r"([\w.-]+)\.xml", r["Identification"])[1],  # type: ignore[index]
        code=code,
        court=f"Conseil d'État, {name}" if code == "CE" else name,
        number=_said(r["Numero_Dossier"]),
        day=re.fullmatch(r"\d{4}-\d\d-\d\d", r["Date_Lecture"])[0],  # type: ignore[index]
        ecli=_said(r.get("Numero_ECLI")),
        kind=_said(r.get("Type_Decision")),
        formation=_said(r.get("Formation_Jugement")),
        weight=_said(r.get("Code_Publication")),
        changed=_said(r.get("lastModified")),
        text=r.get("paragraph") or "",
    )
    if not (found.code and found.number and isinstance(found.text, str)):
        raise ValueError("a record without court or number")
    return found


def _get(path: str) -> tuple[list[Decision], int, bytes, dict[str, str], str]:
    """(the decisions in an answer, how many there are, the answer, its headers, its address)."""
    status, body, headers, url = cached_get(f"{API}/{path}", headers={"Accept": "application/json"}, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    if status != 200:
        moved = ". The address is not documented and may have changed" if status in (404, 410) else ""
        die(f"the site of the French administrative courts answered HTTP {status}, which says nothing about the decision: {url}{moved}", EXIT_UPSTREAM, tool=TOOL)
    answer = parse_json(body, "the site of the French administrative courts", tool=TOOL)
    try:
        hits = answer["decisions"]["body"]["hits"]
        found, total = [_decision(h) for h in hits["hits"]], hits["total"]["value"]
        if type(total) is not int or total < len(found) or bool(total) != bool(found):
            raise ValueError("the count does not fit the list")
    except (KeyError, TypeError, ValueError, AttributeError):
        die(f"the site of the French administrative courts answered in a form this command does not know, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)
    return found, total, body, headers, url


# ---------------- search ----------------


def _plain(name: str) -> str:
    bare = "".join(c for c in unicodedata.normalize("NFKD", name.casefold()) if not unicodedata.combining(c))
    return re.sub(r"\W+", " ", bare).strip()


def _courts(asked: str | None) -> str:
    """The codes of the courts asked for: "CE", "CAA", "TA", "CAA59", "CAA Douai", "TA Rouen"."""
    if not asked:
        return ""
    names = {_plain(code): codes for code, codes in _GROUPS.items()}
    for kind, courts in (("CAA", APPEAL), ("TA", TRIBUNALS)):
        names |= {key: code for code, city in courts.items() for key in (_plain(code), _plain(f"{kind} {city}"))}
    if not (codes := names.get(_plain(asked))):
        die(f"{asked!r} is not a court of this site: CE (Conseil d'État), CAA or TA for all of them, CAA with {', '.join(APPEAL.values())}, or TA with {', '.join(TRIBUNALS.values())}", EXIT_USAGE, tool=TOOL)
    return codes


def _query(words: str) -> str:
    """The words in the language of the site's search, each of them required."""
    if words.count('"') % 2:
        die('a quotation mark is missing: write a phrase as "bilan carbone"', EXIT_USAGE, tool=TOOL)
    out = []
    for phrase, word in re.findall(r'"([^"]*)"|([^\s"]+)', words):
        if word.startswith("-"):
            die(f"{word!r}: this search cannot leave a word out; ask only for words that must be there", EXIT_USAGE, tool=TOOL)
        if re.fullmatch(r"\w{3,}\*", word):  # "climat*", which works outside quotation marks only
            out.append(f"+{word}")
        elif "*" in phrase + word:
            die("a * can only end a single word of three letters or more: climat*", EXIT_USAGE, tool=TOOL)
        elif re.search(r"\w", clean := " ".join(re.sub(r"[/\\]", " ", phrase or word).split())):  # the site cannot take a slash
            out.append(f'+"{clean}"')
    if not out:
        die("give words of the decision: this site cannot search by day or court alone", EXIT_USAGE, tool=TOOL)
    return " ".join(out)


def _show(d: Decision) -> None:
    emit({
        "id": d.id, "title": d.title, "court": d.court, "decision_date": d.day, "type": d.kind, "file_number": d.number, **({"ecli": d.ecli} if d.ecli else {}), **({"formation": d.formation} if d.formation else {}),
        **({"published": WEIGHT[d.weight]} if d.weight in WEIGHT else {}), "citation_url": PAGE + d.id, "fetch": f"fazan law fr-courts text {d.id}",
    })


def cmd_search(a: argparse.Namespace) -> None:
    frm, to = (_law._check_date8(d, flag) for d, flag in ((a.frm, "--from"), (a.to, "--to")))
    if a.limit < 1 or a.limit > 100:
        die("--limit goes from 1 to 100: read single decisions, never the whole list", EXIT_USAGE, tool=TOOL)
    if frm and to and frm > to:
        die("--from is later than --to", EXIT_USAGE, tool=TOOL)
    words, courts = quote(_query(a.query), safe=""), _courts(a.court)
    first, last = _law._iso_date(frm or "20000101"), _law._iso_date(to or _law._today8())
    if frm or to:
        path = f"model_search_date_juri/openData/Date_Lecture/{words}/{courts}/{first}/{last}" if courts else f"model_searchANDdates/openData/Date_Lecture/{words}/{first}/{last}"
    else:
        path = f"model_search_juri/openData/{courts}/{words}" if courts else f"Simple_Search/openData/{words}"
    found, total, *_ = _get(f"{path}/{a.limit}")
    if any((courts and d.code not in courts.split(",")) or ((frm or to) and not first <= d.day <= last) for d in found):
        die("the site gave decisions of other courts or days than those asked for, so its answer cannot be used", EXIT_UPSTREAM, tool=TOOL)
    if not found:
        die(f"no decision has all these words. The search knows no other forms of a word: try climat* or fewer words. {SCOPE}", EXIT_NOT_FOUND, tool=TOOL)
    info(f"{total} found, {min(len(found), a.limit)} shown, the newest first. Each has all the words, in any place, also where a party speaks. Not on this site: the ordinary courts, such as the Cour de cassation, and decisions from before the end of 2021 (tribunals: the middle of 2022)", tool=TOOL)
    for d in found[: a.limit]:
        _show(d)


# ---------------- one decision ----------------


def _by_number(number: str) -> list[Decision]:
    """Every decision with this number. Ends the run when there is none."""
    found, total, *_ = _get(f"Simple_Search/openData/{quote(f'Numero_Dossier:{chr(34)}{number}{chr(34)}', safe='')}/{MOST}")
    right = [d for d in found if d.number.upper() == number]
    if found and (len(right) < len(found) or total > len(found)):
        die(f"the site did not give the decisions with the number {number}, but others too: its search has changed, so this shows nothing", EXIT_UPSTREAM, tool=TOOL)
    if right:
        return right
    # A search that no longer knows the field would find nothing either, so ask for the number as a word too.
    found, total, *_ = _get(f"Simple_Search/openData/{quote(f'+{chr(34)}{number}{chr(34)}', safe='')}/{MOST}")
    if right := [d for d in found if d.number.upper() == number]:
        return right
    if total > len(found):
        die(f"{total} decisions name {number}, too many to see whether one of them has it as its own number", EXIT_UPSTREAM, tool=TOOL)
    named = f" {total} other decision(s) only name it, such as {found[0].title}." if found else ""
    die(f"the site has no decision with the number {number}.{named} This does not show that there is none. {SCOPE}", EXIT_NOT_FOUND, tool=TOOL)
    raise AssertionError("unreachable")


def _choose(found: list[Decision], asked: str) -> str:
    if len(found) == 1:
        return found[0].id
    for d in sorted(found, key=lambda d: (d.day, d.id)):
        _show(d)
    die(f"{len(found)} decisions have the number {asked}: each tribunal counts for itself, and one case can have several decisions. Choose by court and day, and ask with the id", EXIT_USAGE, tool=TOOL)
    raise AssertionError("unreachable")


def _resolve(asked: str) -> str:
    """The id of the one decision asked for. Ends the run when there is none, or more than one."""
    text = " ".join(unquote(asked).split())
    if address := re.search(ADDRESS, text, re.I):
        text = address[1]
    text = text.removesuffix(".xml").upper()
    if re.fullmatch(rf"(?:{_COURT})/{_DOCUMENT}", text):
        return text
    if re.fullmatch(_DOCUMENT, text):
        return _choose([d for d in _by_number(text.split("_")[1]) if d.document.upper() == text] or _none(asked), text)
    if re.fullmatch(ECLI, text):
        number, day = text.rsplit(":", 1)[1].split(".")
        kind = re.match(r"CE|CAA|TA", text.split(":")[2])[0]  # type: ignore[index]
        same = [d for d in _by_number(number) if d.day == _law._iso_date(day) and d.code.startswith(kind)]
        right = [d for d in same if not d.ecli or d.ecli.upper() == text]
        if same and not right:
            for d in same:
                _show(d)
            die(f"no decision has the ECLI {text}; the one listed has its number and day, but another ECLI", EXIT_USAGE, tool=TOOL)
        return _choose(right or _none(asked), text)
    number = re.sub(r"^(?:(?:CE|CAA|TA|N[°ºO]S?\.?)\s*)+(?=\d)", "", text)
    number = re.sub(r"(?<=\d)[ .](?=\d{3}(?!\d))", "", number)  # "467 982"
    number = re.sub(r"^(\d{7})/\d[\d-]*$", r"\1", number)  # Paris prints the section after it: "2301234/6-1"
    if not _NUMBER.fullmatch(number):
        die(f"{asked!r} is not a number of a French administrative court: write 467982 (Conseil d'État), 22PA01234 (appeal court), 2301234 (tribunal), an ECLI:FR:CE..., or an id from the search", EXIT_USAGE, tool=TOOL)
    return _choose(_by_number(number), number)


def _none(asked: str) -> list[Decision]:
    die(f"the site has decisions with this number, but not {asked}: ask with the number alone to see them", EXIT_NOT_FOUND, tool=TOOL)
    raise AssertionError("unreachable")


def cmd_text(a: argparse.Namespace) -> None:
    wanted = _resolve(a.id)
    found, _, body, headers, url = _get(f"elastic/decisions/{wanted}")
    if not found:
        die(f"the site has no decision {wanted}. This does not show that there is none. {SCOPE}", EXIT_NOT_FOUND, tool=TOOL)
    d = found[0]
    if len(found) > 1 or d.id.upper() != wanted or d.number.upper() != d.document.upper().split("_")[1]:
        die(f"the site answered with something that is not the decision {wanted}", EXIT_UPSTREAM, tool=TOOL)
    if not (lines := [line.strip() for line in d.text.split("$$$") if line.strip()]):
        die(f"the site has only the record of this decision, and no words of it: {PAGE}{d.id}", EXIT_UPSTREAM, tool=TOOL)
    day = d.day if d.document.endswith(d.day.replace("-", "")) and d.day.replace("-", "") <= _law._today8() else None
    if not day:
        info(f"WARNING: the site gives no certain day of decision (record: {d.day}, name of the file: {d.document}): read it in the decision before you cite it", tool=TOOL)
    by_ecli = re.fullmatch(ECLI, a.id.strip(), re.I) and not d.ecli
    if by_ecli:
        info("WARNING: the site gives no ECLI for this decision: it was found by the number and the day in yours, so compare the court", tool=TOOL)
    info("the site does not say whether a decision was appealed, quashed or corrected: look for that before you rely on it", tool=TOOL)
    loaded = headers[RETRIEVED_AT][:10]
    _law.save_document(
        a.out,
        safe_filename(f"FR_{d.code}_{d.document}"),
        ".json",
        body,
        "\n\n".join(lines),
        kind="judgment",
        title=d.title,
        fields={
            "id": d.id, "jurisdiction": "fr", "official": True, "court": d.court, "title": d.title, "type": d.kind, "formation": d.formation, "file_numbers": d.number, "ecli": d.ecli or None,
            "identity": "unconfirmed" if by_ecli else "confirmed", "version_or_as_of": day, "decision_date": day, "published": WEIGHT.get(d.weight, d.weight), "last_change_on_site": d.changed,
            "credit": f"{CREDIT}. Document chargé sur le site source le {loaded}",
            "terms": "The words are those of the source, unchanged. Say of a quotation that it is a part of the decision, and link the whole",
        },
        source_url=url,
        retrieved_at=headers[RETRIEVED_AT],
        citation_url=PAGE + d.id,
        min_text=0,
    )


def add_parser(top: Any) -> None:
    fr = top.add_parser("fr-courts", help="Decisions of the French administrative courts (Conseil d'État, appeal courts, tribunals), without the Cour de cassation and the other ordinary courts").add_subparsers(dest="cmd", required=True)
    p = fr.add_parser(
        "search", help="Search the decisions by words, court and day",
        description=f"Searches the whole text of the decisions and their numbers, not summaries: a word can stand in the claims of a party. All words must be there, without regard to accents, and only in the form you write. {SCOPE}.",
    )
    p.add_argument("query", help='French words, "a phrase", or the beginning of a word: climat*')
    p.add_argument("--court", help='CE, CAA (every appeal court), TA (every tribunal), or one: "CAA Douai", "TA Rouen"')
    p.add_argument("--from", dest="frm", help="Decided on or after YYYYMMDD")
    p.add_argument("--to", help="Decided on or before YYYYMMDD")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(fn=cmd_search)
    p = fr.add_parser("text", help="Download one decision (the official record and its text)")
    p.add_argument("id", help="number (467982, 22PA01234, 2301234), ECLI:FR:CE..., id from the search (TA76/DTA_..._20230824) or address on the site; several decisions with one number are listed")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
