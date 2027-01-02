"""Law of France from Légifrance: `fazan law fr search|text|applicable`, through the API of its publisher (DILA) on the platform PISTE.

Légifrance keeps every version of every article, each with its first and last day, the acts that made it, and the notes of its editors. The API
wants a free pair of keys of the user, for which it gives an access token of one hour. `cached_get` keeps the token out of everything that is
saved, printed or logged. What was found on 30 December 2026, on the production service (its sandbox has other data):

  - A day given in milliseconds is midnight UTC, also in summer. 2999-01-01 means that there is no last day, and 2222-02-22 that a start or an
    end waits for an event. Here both have no day (`NEVER`).
  - `dateFin` is the first day on which the version no longer holds.
  - MODIFIE_MORT_NE: a version that was changed again before its start. Its last day is before its first one, and it was never law.
  - A version can be marked as changed and still have no last day, so that two versions of one article hold on the same day.
  - The search by the number of an article knows all its versions, also those of an older article with the same number. Its pages overlap, so
    all are asked for at once and counted. "R421-1" does not find "R*421-1".
  - A day before the first text of an act gives HTTP 400, as an identifier that does not exist does. For some acts the first text is
    younger than the act.
  - The table of contents of the Code du travail is 18 MB, so an article of a code is found by the search, and one of another act in its text.
  - A note (NOTA) is not law, but often the only place on the page that says from when the words count, or that a court struck them. The day
    of a version can differ from what the changing act says of older cases: that is read in the Journal officiel.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import json
import os
import re
import threading
import time
from typing import Any, Callable, Iterable, Iterator
from urllib.parse import urlencode

from lxml import etree, html as lxml_html

from fazan import _law, applicable
from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, now_iso, run_memo, safe_filename, write_artifact
from fazan.act import PLACES, recognise
from fazan.dated_text import ALONE, IMAGE, LONG_RECENT, MAX_BETWEEN, MAX_RULES, NEVER, NO_WORDS, By
from fazan.passages import RULES, SECTION, heading, note
from fazan.stored import completeness

TOOL = "law"
TOKEN = "https://oauth.piste.gouv.fr/api/oauth/token"
API = "https://api.piste.gouv.fr/dila/legifrance/lf-engine-app"
SITE = "https://www.legifrance.gouv.fr"
KEYS = ("PISTE_CLIENT_ID", "PISTE_CLIENT_SECRET")
GET_KEY = (
    "Free: make an account at https://piste.gouv.fr, accept the terms of Légifrance under API > Consentement CGU API, make a PRODUCTION application, tick Légifrance in it, "
    "and take its OAuth pair (client id and client secret), which is not its \"API Key\" pair"
)
PACE = 1.1  # seconds between two requests
MOST = 90_000_000
PAGE = 100  # the most the service gives in one answer
FOUND = 50  # acts asked for in one search
SHOWN_OTHERS = 15
_LAST_REAL = "21000101"  # a day after this one was invented by the source
_NOTE = note("legifrance.gouv.fr")

_NEVER_LAW = "MODIFIE_MORT_NE"
_HOLDS = {"VIGUEUR", "VIGUEUR_DIFF", "ABROGE_DIFF"}
# How a version ended, when no other one of the article took its place.
_OVER = {
    "ABROGE": "repealed", "PERIME": "lapsed (périmé), by the word of Légifrance and not by an act that repeals it", "DISJOINT": "taken out of the code (disjoint)",
    "TRANSFERE": "moved to another number", "ANNULE": "annulled by a court",
}
_KNOWN = {*_HOLDS, *_OVER, _NEVER_LAW, "MODIFIE"}
_SHORT = {
    "constitution": "JORFTEXT000000571356", "cgi": "code-general-des-impots", "lpf": "livre-des-procedures-fiscales", "cpc": "code-de-procedure-civile", "cpp": "code-de-procedure-penale",
    "css": "code-de-la-securite-sociale", "cgct": "code-general-des-collectivites-territoriales", "crpa": "code-des-relations-entre-le-public-et-l-administration",
    "cja": "code-de-justice-administrative", "ceseda": "code-de-l-entree-et-du-sejour-des-etrangers-et-du-droit-d-asile",
}
_LINKS_END = re.compile(r"ABROG|ANNUL|PERI|P[EÉ]REMPTION|TRANSF|DISJ", re.I)
_LINKS_FIRST = re.compile(r"CODIF|CREA|CREE|CRÉ", re.I)  # repeated on the later versions
_LINKS_MOVE = re.compile(r"DEPLAC|RECTIF", re.I)  # nothing is said on the words

_GONE = re.compile(r"\W*(?:(?:l'|cet |le présent )?article )?(?:a été )?(?:abrogé|supprimé|périmé|annulé|transféré|disjoint)e?s?\W*", re.I)
_STARTS = r"entr(?:e|ent|era|eront|ée|ées|er)\b[^.;]{0,60} en (?:vigueur|application)|en vigueur|pr(?:end|ennent|endra|endront) effet"
_TIMED = re.compile(
    rf"{_STARTS}|à compter|à partir d|jusqu'(?:au|à)|au plus tard|appliqu|applicab|transitoire|différ|expériment|caduc|cess(?:e|ent|era|eront)\b|rétroacti|postérieur|antérieur|abrog", re.I
)
_COURT = re.compile(r"Conseil constitutionnel|décision[^.]{0,60}Conseil d['’][EÉ]tat|Conseil d['’][EÉ]tat[^.]{0,60}décision|\bQPC\b|annul|inconstitution|illég|contraires?\b", re.I)
_SPEAKS = re.compile(
    rf"{_STARTS}|dispositions? transitoires?|à titre transitoire|application immédiate|\ben cours\b|jusqu'(?:au|à la date|à l'entrée|à la publication)"
    r"|(?:applicables?|s'appliquent?|s'appliqueront|s'appliquera)\b[^.;]{0,200}\b(?:conclus?|conclues?|postérieur|antérieur|introduites?|nés?|nées?|ouvert|engagé|à compter|à partir|date|publication|vigueur)"
    r"|(?:demeure|reste)(?:nt|ront|ra)? (?:régi|soumis|applicable)|\bà compter d[ue]\b", re.I,
)
# The act itself is what starts or applies: "La présente loi entre en vigueur ...", but not "antérieure à la présente loi".
_OF_THE_ACT = re.compile(
    rf"(?:^|[.,:;–—-]\s*)(?:les (?:autres )?dispositions d(?:e la|u) |l'ensemble des dispositions d(?:e la|u) |la |le |les )présente?s?\s+(?:loi|ordonnance|décret|arrêté|dispositions?|texte)\b[^.;]{{0,160}}(?:{_STARTS}|appliqu|applicab)", re.I,
)
# What holds for older cases: "Les contrats en cours à la date d'entrée en vigueur de la présente loi demeurent soumis ..."
_OLDER = re.compile(
    r"(?:demeure|reste)(?:nt|ront|ra)? (?:soumis|régi|applicable)|\ben cours à la date|\b(?:contrat|bail|instance|procédure|litige|situation)\w* [^.;]{0,60}en cours"
    r"|(?:conclu|introduit|engagé|né|ouvert|formé|déposé|signé|intervenu)e?s? (?:avant|antérieurement|à compter|postérieurement|après)", re.I,
)
_ITSELF = re.compile(r"\bprésent article\b|\b(?:le|les|du|des|au|aux) (?:même |présent |[\d° ,àet]+ d[ue] )?(?-i:[IVXL]+)\b|\bcode\b|\bn[°º]", re.I)  # it speaks of its own article, or of another text
_QUOTED = re.compile(r'«[^»]*»?|(?m:^\s*["“][^\n]*)|["“][^"”\n]*["”]')
_BLOCK = re.compile(r"[IVXL]+(?:\s*(?:bis|ter|quater|quinquies|sexies))?\s*\.?\s*[-–—―]")
_LEFT_OUT = "[...]"


def _flat(words: object) -> str:
    return " ".join(str(words or "").split())


def _iso(day: str) -> str:
    return _law._iso_date(day)


# ---------------- the service ----------------


_held: dict[tuple[str, ...], tuple[float, str]] = {}  # the token of this run, in memory only
_login = threading.Lock()


def keys() -> tuple[str, ...]:
    """The person's own pair; ends the run when there is none."""
    pair = tuple(os.environ.get(name, "").strip() for name in KEYS)
    if not all(pair):
        die(f"nothing was looked up: the law of France needs a pair of keys of your own in the environment variables {' and '.join(KEYS)}. {GET_KEY}", EXIT_CREDS, tool=TOOL)
    if not all(k.isascii() and k.isprintable() for k in pair):
        die(f"{' or '.join(KEYS)} holds characters that no key has: copy it again", EXIT_CREDS, tool=TOOL)
    return pair


def _token() -> str:
    pair = keys()
    with _login:
        until, held = _held.get(pair, (0.0, ""))
        if time.monotonic() < until:
            return held
        asked = {"grant_type": "client_credentials", "client_id": pair[0], "client_secret": pair[1], "scope": "openid"}
        status, body, _, _ = cached_get(
            TOKEN, body=urlencode(asked).encode(), headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
            follow_redirects=False, timeout=60.0, min_interval_s=PACE, tool=TOOL,
        )
        if status in (400, 401, 403):  # the answer is not repeated: it could hold a key
            die(f"PISTE did not accept {' and '.join(KEYS)} (HTTP {status}). {GET_KEY}", EXIT_CREDS, tool=TOOL)
        try:
            said = json.loads(body) if status == 200 else {}
            token, lasts = said.get("access_token"), float(said.get("expires_in") or 0)
        except (ValueError, TypeError, AttributeError):
            token, lasts = None, 0.0
        if not (isinstance(token, str) and token and token.isascii() and token.isprintable()):
            die(f"the login of PISTE gave no token (HTTP {status}). This says nothing about the law; try again later", EXIT_UPSTREAM, tool=TOOL)
        _held[pair] = time.monotonic() + max(lasts - 120, 0), token
        return token


@dataclass(frozen=True)
class Answer:
    said: dict[str, Any]
    body: bytes
    when: str
    url: str


def _not_json(body: bytes, _headers: Any = None) -> str | None:
    try:
        return None if isinstance(json.loads(body), dict) else "an answer in another form"
    except ValueError:
        return "no readable answer"


def _ask(path: str, name: str = "", /, **asked: Any) -> Answer | None:
    """The answer to one question. None: the service has no such text, or none for that day, which it does not tell apart."""
    keys()
    status, body, headers, _ = cached_get(
        API + path, json_body=asked, headers={"Accept": "application/json"}, token=_token, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=PACE, largest=MOST, check=_not_json, tool=TOOL,
    )
    url = f"{API}{path}" + (f"#{name}" if name else "")
    if status in (401, 403):
        die(f"PISTE let the login pass and refused the question (HTTP {status}): the application may lack Légifrance, or the terms are not accepted yet. {GET_KEY}", EXIT_CREDS, tool=TOOL)
    if status == 400 and "expression à valider est fausse" in body.decode("utf-8", "replace"):
        return None
    if status != 200:
        die(f"Légifrance answered HTTP {status} to {url}. This says nothing about the law; try again later", EXIT_UPSTREAM, tool=TOOL)
    return Answer(json.loads(body), body, headers.get(RETRIEVED_AT, ""), url)


def _misread(url: str, why: object) -> None:
    die(f"the answer of Légifrance for {url} was not understood ({why}). Read the law at {SITE}", EXIT_UPSTREAM, tool=TOOL)


def day_of(said: object) -> str:
    """A day of the service as YYYYMMDD: "" when there is none, NEVER for an invented one."""
    if said in (None, ""):
        return ""
    if isinstance(said, (int, float)):
        # Windows' timestamp conversion cannot read dates before 1970.
        moment = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=said)
        if moment.hour or moment.minute:
            raise ValueError(f"a day that does not begin at midnight UTC: {said}")
        day = moment.strftime("%Y%m%d").zfill(8)
    else:
        day = re.sub(r"\D", "", str(said)[:10])
        datetime.strptime(day, "%Y%m%d")
    return NEVER if day >= _LAST_REAL else day


# ---------------- the words of an article ----------------


_BLOCKS = {"p", "div", "li", "ul", "ol", "table", "thead", "tbody", "tfoot", "tr", "caption", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "dl", "dt", "dd", "center", "hr", "section"}
_INLINE = {"a", "b", "i", "u", "em", "strong", "span", "font", "sup", "sub", "small", "big", "td", "th", "br", "ins", "tt", "col", "colgroup", "abbr", "cite", "q", "mark", "nobr"}
_PICTURES = {"img", "svg", "object", "embed", "math", "canvas", "iframe", "map", "video", "audio"}
_RAISED = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")
_LOWERED = str.maketrans("0123456789+-", "₀₁₂₃₄₅₆₇₈₉₊₋")


def words_of(markup: object) -> tuple[tuple[str, ...], str]:
    """(the lines, the names of marks that are not known here)"""
    if not str(markup or "").strip():
        return (), ""
    root = lxml_html.fragment_fromstring(str(markup).replace("\x00", ""), create_parent="div")
    out: list[str] = []
    held: list[str] = []
    odd: set[str] = set()

    def flush() -> None:
        words = _flat("".join(held)).strip(" |")
        if words:
            out.append(words)
        held.clear()

    def walk(e: Any) -> None:
        held.append(e.text or "")
        for child in e:
            tag = child.tag if isinstance(child.tag, str) else ""
            if tag in _BLOCKS or tag == "br":
                flush()
            if tag in _PICTURES:
                held.append(f" {IMAGE} ")
            elif tag in ("sup", "sub") and re.fullmatch(r"\s*[-+]?\d+\s*", said := "".join(child.itertext())):
                held.append(said.strip().translate(_RAISED if tag == "sup" else _LOWERED))  # m² is not m2, and 10³ not 103
            elif tag:
                if tag not in _BLOCKS | _INLINE:
                    odd.add(tag)
                walk(child)
                if tag in ("td", "th"):
                    held.append(" | ")
            if tag in _BLOCKS and tag != "tr" or tag == "tr":
                flush()
            held.append(child.tail or "")

    walk(root)
    flush()
    return tuple(out), ", ".join(sorted(odd))


def official_form(asked: str) -> str:
    """A number as Légifrance writes it: "art. L. 3121-27" -> "L3121-27", "R.* 123-1" -> "R*123-1", "1er" -> "1"."""
    said = _flat(asked).replace("’", "'").replace("\u2011", "-").replace("–", "-").replace("\u00a0", " ")
    said = re.sub(r"^(?:articles?|art\.?)\s+(?=\S)", "", said, flags=re.I)
    said = re.sub(r"\s+(?:du|de la|de l'|des)\s*(?:code|loi|ordonnance|décret|constitution|livre)\b.*$", "", said, flags=re.I)
    said = re.sub(r"[,\s]+(?:al(?:inéa)?s?\.?|§)\s*\d.*$", "", said, flags=re.I)
    if m := re.fullmatch(r"(L\.?\s*O|[LRDA])\s*\.?\s*(\*?)\s*\.?\s*(\d.*)", said, re.I):
        return f"{re.sub(r'[^A-Z]', '', m[1].upper())}{m[2]}{m[3]}"
    said = re.sub(r"^(\d+)\s*er\b", r"\1", said)
    return "1" if said.lower() == "premier" else said


def _key(number: object) -> str:
    """A number as it is compared. The star of "R*421-1" is left out: people do not write it, and where both exist both are shown."""
    return re.sub(r"[\s.*()]", "", official_form(str(number or "")).lower().translate(str.maketrans("éèêà", "eeea")))


@dataclass(frozen=True)
class Link:
    """What an act did to an article."""

    act: str  # JORFTEXT...
    name: str
    article: str
    ends: bool
    moves: bool
    first: bool  # it made the article, whichever version names it
    made: str  # the day of the act


@dataclass(frozen=True)
class Row:
    """A version of an article, without its words."""

    id: str
    state: str
    begins: str
    ends: str
    kind: str = ""

    @property
    def real(self) -> bool:
        return self.state != _NEVER_LAW and self.begins < self.ends


@dataclass(frozen=True)
class Article:
    id: str
    cid: str  # what all its versions share
    number: str
    row: Row
    lines: tuple[str, ...]
    notes: tuple[str, ...]
    links: tuple[Link, ...]
    where: str  # the title it stands under
    elsewhere: tuple[str, ...] = ()  # numbers under which Légifrance knows the same rule on other days
    versions: tuple[Row, ...] = ()
    odd: str = ""
    text: str = ""  # the act it stands in
    title: str = ""  # of that act
    answer: Answer | None = None

    @property
    def label(self) -> str:
        return f"Article {self.number}" if re.match(r"(?:LO|[LRDA])?\*?\d", self.number) else self.number or "Text without a number"

    @property
    def gone(self) -> bool:
        return bool(_GONE.fullmatch(" ".join(self.lines)))

    @property
    def said(self) -> str:
        return " ".join(self.lines)

    def link(self, code: bool, day: str = "") -> str:
        day = max(day, self.row.begins) if day else self.row.begins
        return f"{SITE}/{'codes' if code else 'loda'}/article_lc/{self.id}" + (f"/{_iso(day)}" if day and day != NEVER else "")


def _links(rows: Iterable[dict[str, Any]]) -> tuple[Link, ...]:
    """The acts that made or ended a version. The same list names what an article itself did to others: there the direction is the other one."""
    out = []
    for r in rows or []:
        kind, way = str(r.get("linkType") or "").upper(), r.get("linkOrientation")
        act = str(r.get("textCid") or "")
        if act.startswith("JORFTEXT") and way == ("cible" if kind.endswith(("E", "É")) else "source"):
            name = re.sub(r"\s*(?:\([^()]*\))?\s*JORF \d.*$|\s*\([A-Za-z]*\)\s*$|, v\. init\.\s*$", "", _flat(r.get("textTitle")))
            out.append(Link(act, re.sub(r"\s+-?\s*art\. .*$", "", name) or act, _flat(r.get("articleNum")), bool(_LINKS_END.search(kind)), bool(_LINKS_MOVE.search(kind)), bool(_LINKS_FIRST.match(kind)), day_of(r.get("datePubliTexte"))))
    return tuple(out)


def _row(said: dict[str, Any], number: str = "id") -> Row:
    return Row(str(said[number]), str(said.get("etat") or said.get("legalStatus")), day_of(said["dateDebut"]), day_of(said["dateFin"]), str(said.get("type") or ""))


def _notes(*markups: object) -> tuple[str, ...]:
    return tuple(dict.fromkeys(line for markup in markups for line in words_of(markup)[0]))


def _elsewhere(rows: Iterable[dict[str, Any]], text: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(re.sub(r"\s*\([A-Za-z]*\)\s*$", "", _flat(r.get("textTitle"))) for r in rows or [] if r.get("articleNum")))


def article(ident: str) -> Article | None:
    """One version of an article, with its words, its notes, the acts that made it and the list of all its versions."""
    answer = _ask("/consult/getArticle", ident, id=ident)
    said = answer.said.get("article") if answer else None
    if not answer or not said:
        return None
    try:
        lines, odd = words_of(said.get("texteHtml") or said.get("texte"))
        titles = said.get("textTitles") or [{}]
        cid = next((str(t["cid"]) for t in titles if t.get("cid")), "")
        return Article(
            ident, str(said.get("cid") or ident), _flat(said.get("num")), _row(said), lines, _notes(said.get("notaHtml") or said.get("nota"), said.get("infosComplementairesHtml") or said.get("infosComplementaires")),
            _links(said.get("lienModifications")), _flat(said.get("sectionParentTitre")), _elsewhere(said.get("lienConcordes"), cid), tuple(_row(v) for v in said.get("articleVersions") or []), odd,
            cid, _flat(titles[0].get("titreLong") or titles[0].get("titre")), answer,
        )
    except (KeyError, TypeError, ValueError, AttributeError, etree.LxmlError) as exc:
        _misread(answer.url, exc)
        raise AssertionError("unreachable") from exc


# ---------------- a text ----------------


@dataclass(frozen=True)
class Law:
    id: str  # LEGITEXT... for a code, JORFTEXT... for another act
    title: str
    code: bool
    began: str = ""  # of a code: the first day of its first text
    over: str = ""
    published: str = ""  # of another act
    asked: str = ""  # the identifier of the article that the address names
    others: tuple[str, ...] = ()  # codes with nearly the same name

    @property
    def number(self) -> str:
        return f"fr/{self.id}"

    @property
    def link(self) -> str:
        return f"{SITE}/codes/texte_lc/{self.id}/" if self.code else f"{SITE}/loda/id/{self.id}/"


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower().translate(str.maketrans("àâäçéèêëîïôöùûüœ’", "aaaceeeeiioouuuo'")).replace("œ", "oe")).strip("-")


def codes() -> list[Law]:
    """All codes, those in force first. The pages of this list overlap, so each half is asked for in one page."""
    out: list[Law] = []
    for states in (["VIGUEUR"], ["ABROGE"]):
        answer = _ask("/list/code", "+".join(states), states=states, pageNumber=1, pageSize=PAGE, sort="TITLE_ASC")
        try:
            rows = answer.said["results"] if answer else []
            if not rows and states == ["VIGUEUR"] or answer and int(answer.said.get("totalResultNumber") or 0) > len(rows):
                raise ValueError("the list of codes is not whole")
            out += [Law(str(r["cid"]), _flat(r["titre"]), True, day_of(r["dateDebut"]), "" if (over := day_of(r["dateFin"])) == NEVER else over) for r in rows]
        except (KeyError, TypeError, ValueError) as exc:
            _misread(f"{API}/list/code", exc)
    return out


def _with_others(code: Law, every: list[Law]) -> Law:
    """The code, with the names of those that came before or after it: "Code de la consommation (ancien)"."""
    name = lambda c: re.sub(r"-(?:ancien|nouveau|edition|\d).*$", "", _slug(c.title))  # noqa: E731
    return replace(code, others=tuple(f"{c.title} ({c.number})" for c in every if c.id != code.id and name(c) == name(code)))


def _code(name: str) -> Law:
    asked = re.sub(r"^(?:le|la|les|l)-", "", _slug(name.removeprefix("fr/")))
    asked = _SHORT.get(asked, asked)
    every = codes()
    near = [c for c in every if _slug(c.title).startswith(asked)] or [c for c in every if set(asked.split("-")) <= set(_slug(c.title).split("-"))]
    exact = [c for c in near if _slug(c.title) == asked]
    if exact:
        return _with_others(exact[0], every)
    listed = "; ".join(f"{c.number} {c.title}" for c in near[:12])
    die(
        f"{name!r} is not the name of a French code or the number of an act. " + (f"Codes with these words: {listed}" if near else "Find it with `fazan search --in fr WORDS`") +
        ". Write a code by its name, another act by its number (\"loi n° 89-462\") or any text by its identifier (LEGITEXT..., JORFTEXT...)", EXIT_NOT_FOUND if near or asked.startswith("code") else EXIT_USAGE, tool=TOOL,
    )
    raise AssertionError("unreachable")


def _criteria(*fields: tuple[str, str, str]) -> list[dict[str, Any]]:
    return [{"typeChamp": field, "operateur": "ET", "criteres": [{"typeRecherche": how, "valeur": value, "operateur": "ET"}]} for field, how, value in fields]


def _search(fond: str, fields: list[dict[str, Any]], filters: list[dict[str, Any]], size: int, by: str) -> Answer:
    asked = {"champs": fields, "filtres": filters, "pageNumber": 1, "pageSize": size, "operateur": "ET", "sort": "PERTINENCE", "typePagination": by}
    answer = _ask("/search", _flat(fields[-1]["criteres"][0]["valeur"]), fond=fond, recherche=asked)
    if not answer or not isinstance(answer.said.get("results"), list):
        _misread(f"{API}/search", "no list of results")
    return answer  # type: ignore[return-value]


@dataclass(frozen=True)
class Found:
    id: str
    title: str
    nature: str
    state: str
    number: str


def _acts(answer: Answer) -> list[Found]:
    out = []
    try:
        for r in answer.said["results"]:
            title = next(t for t in r["titles"] if str(t.get("cid")).startswith(("JORFTEXT", "LEGITEXT")))
            out.append(Found(str(title["cid"]), _flat(re.sub(r"</?mark>", "", str(title["title"]))), str(r.get("nature") or ""), str(r.get("etat") or title.get("legalStatus") or ""), str(r.get("num") or "")))
    except (KeyError, TypeError, StopIteration) as exc:
        _misread(answer.url, exc)
    return out


def _numbered(kind: str, number: str) -> str:
    """The identifier of an act by its number."""
    found = [f for f in _acts(_search("LODA_ETAT", _criteria(("NUM", "EXACTE", number)), [], 20, "DEFAUT")) if (not f.number or f.number == number) and re.search(rf"n\s?[°ºo]\s?{re.escape(number)}(?!\d)", f.title)]
    held = {f.id: f for f in found if not kind or f.nature.upper().replace("_", "-").startswith(kind.partition("-")[0].upper())}
    if len(held) == 1:
        return next(iter(held))
    if held:
        die(f"{len(held)} acts have the number {number}: {'; '.join(f'fr/{f.id} {f.title}' for f in held.values())}. Ask with the identifier of one", EXIT_USAGE, tool=TOOL)
    also = "; ".join(f"fr/{f.id} {f.title}" for f in found)
    die(f"Légifrance has no consolidated text of a {kind or 'text'} n° {number}" + (f". This number belongs to {also}" if also else ". An act that only changes others can be in the Journal officiel alone") + f". Look on {SITE}", EXIT_NOT_FOUND, tool=TOOL)
    raise AssertionError("unreachable")


def text_on(law: Law, day: str) -> Answer | None:
    """The whole text of an act on a day. None: the service has none for that day."""
    return run_memo(("fr", law.id, day), lambda: _ask("/consult/legiPart", f"{law.id}-{day}", textId=law.id, date=_iso(day)))


def open_law(asked: str) -> Law:
    said = _flat(asked)
    named = recognise(said)
    if named and named.source != "fr":
        die(f"{asked!r} is a law of {named.jurisdiction!r}, not of France", EXIT_USAGE, tool=TOOL)
    ident = named.id.removeprefix("fr/") if named else _SHORT.get(_slug(said), said) if _slug(said) == "constitution" or _slug(said).startswith("constitution-du-4-octobre-1958") else said
    if _slug(ident).startswith("constitution"):
        ident = _SHORT["constitution"]
    article_asked = named.provision.lstrip("#/") if named else ""
    if re.match(r"(?:LEGI|JORF)ARTI", ident):
        one = article(ident)
        if not one or not one.text:
            die(f"Légifrance has no article {ident}", EXIT_NOT_FOUND, tool=TOOL)
        ident, article_asked = one.text, ident if ident.startswith("LEGI") else one.number
    elif m := re.fullmatch(r"(?:([a-z-]+)/)?(\d{2,4}-\d{1,5})", ident):
        ident = _numbered(m[1] or "", m[2])
    elif not re.match(r"(?:LEGI|JORF)TEXT\d", ident):
        return _code(ident)
    every = codes() if ident.startswith("LEGITEXT") else []
    if code := next((c for c in every if c.id == ident), None):
        return replace(_with_others(code, every), asked=article_asked)
    today = _law._today8()
    law = Law(ident, "", False)
    if not (answer := text_on(law, today)):
        die(
            f"Légifrance has no consolidated text of fr/{ident} for today: the identifier does not exist, the act has not started yet, or it stands in the Journal officiel alone, which this command does not compare. "
            f"Look at {SITE}/jorf/id/{ident}", EXIT_NOT_FOUND, tool=TOOL,
        )
    try:
        cid, published = str(answer.said["cid"]), day_of(answer.said.get("dateParution"))
        state = _flat(answer.said.get("jurisState"))
        law = Law(cid, _flat(answer.said["title"]), False, over="" if state.lower().startswith("vigueur") else day_of(answer.said.get("dateDebutVersion")), published="" if published == NEVER else published, asked=article_asked)
    except (KeyError, TypeError, ValueError) as exc:
        _misread(answer.url, exc)
    if ident not in (cid, answer.said.get("id", "").partition("_")[0]):
        _misread(answer.url, "it is not the text that was asked for")
    return law


def _articles(part: dict[str, Any], above: str = "") -> Iterator[tuple[dict[str, Any], str]]:
    """The articles of a text in their order, each with the title it stands under."""
    held = [(a.get("intOrdre") or 0, 0, a) for a in part.get("articles") or []] + [(s.get("intOrdre") or 0, 1, s) for s in part.get("sections") or []]
    for _, section, it in sorted(held, key=lambda h: h[:2]):
        if section:
            yield from _articles(it, _flat(it.get("title")) or above)
        else:
            yield it, above


def units_of(answer: Answer) -> list[Article]:
    out: dict[str, Article] = {}
    try:
        for a, above in _articles(answer.said):
            lines, odd = words_of(a.get("content"))
            made = Article(str(a["id"]), str(a.get("cid") or a["id"]), _flat(a.get("num")), _row(a), lines, _notes(a.get("nota"), a.get("infosComplementairesHtml")), _links(a.get("lstLienModification")), above, odd=odd, answer=answer)
            out.setdefault(made.id, made)
    except (KeyError, TypeError, ValueError, AttributeError, etree.LxmlError) as exc:
        _misread(answer.url, exc)
    return list(out.values())


# ---------------- the versions of an article ----------------


@dataclass
class History:
    """All versions of the provisions with one number, and what is not known of them."""

    law: Law
    number: str  # as Légifrance writes it
    rows: dict[str, Row]
    cid: str = ""  # only this article, when several have the number
    texts: dict[str, Answer | None] = None  # type: ignore[assignment]  # of an act that is no code: its text on each day
    lost: str = ""  # why versions can be missing

    def read(self, row: Row) -> Article:
        """A version with its words. Its other versions are learned from it: they are listed there by their days, without their numbers."""
        found = run_memo(("fr", row.id), lambda: article(row.id))
        if found is None:
            die(f"Légifrance names the version {row.id} of {self.number} and does not give it. This says nothing about the law; try again later", EXIT_UPSTREAM, tool=TOOL)
        return found


def _rows_of_code(law: Law, number: str) -> tuple[dict[str, Row], str]:
    rows: dict[str, Row] = {}
    lost = ""
    forms = [number]
    if m := re.fullmatch(r"([RD])(\*?)(\d.*)", number):  # people leave out the star, and the search does not forgive it
        forms = [f"{m[1]}{m[3]}", f"{m[1]}*{m[3]}"]
    for form in forms:
        answer = _search("CODE_ETAT", _criteria(("NUM_ARTICLE", "EXACTE", form)), [{"facette": "TEXT_NOM_CODE", "valeurs": [law.title]}], PAGE, "ARTICLE")
        try:
            found = {}
            for r in answer.said["results"]:
                if law.id not in {str(t.get("cid")) for t in r["titles"]}:
                    continue
                for section in r.get("sections") or []:
                    found |= {str(e["id"]): _row(e) for e in section.get("extracts") or [] if str(e.get("id")).startswith("LEGIARTI") and _key(e.get("num")) == _key(form)}
                if int(answer.said.get("totalArticleResultNumber") or 0) > sum(len(s.get("extracts") or []) for s in r.get("sections") or []):
                    lost = f"Légifrance knows {answer.said['totalArticleResultNumber']} versions of {form} and listed fewer, so one can be missing here"
            rows |= found
        except (KeyError, TypeError, ValueError) as exc:
            _misread(answer.url, exc)
    return rows, lost


def history(law: Law, asked: str, days: Iterable[str]) -> History:
    """The versions of what --article names: a number, or the identifier of one version."""
    said, cid = _flat(asked), ""
    if re.fullmatch(r"LEGIARTI\d{12}", said, re.I):
        one = article(said.upper())
        if not one or one.text != law.id:
            die(f"{said} is no article of {law.number} ({law.title})", EXIT_NOT_FOUND, tool=TOOL)
        said, cid = one.number, one.cid
    number = official_form(said)
    if not number:
        die("which provision? Write its number, such as L3121-27, 1240 or \"6 nonies\"", EXIT_USAGE, tool=TOOL)
    if law.code:
        rows, lost = _rows_of_code(law, number)
        return History(law, number, rows, cid, {}, lost)
    texts = {day: text_on(law, day) for day in sorted(set(days))}
    rows = {}
    for answer in texts.values():
        rows |= {u.id: u.row for u in units_of(answer) if (u.cid == cid if cid else _key(u.number) == _key(number))} if answer else {}
    return History(law, number, rows, cid, texts)


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force or unknown
    units: tuple[Article, ...] = ()
    mark: str = ""  # why there are no words
    unread: tuple[str, ...] = ()  # why the words of the day are not known
    near: tuple[Article, ...] = ()  # the versions before and after a day without one


def _none(h: History, day: str) -> Wording:
    """A day on which no version holds: why not."""
    law, today = h.law, _law._today8()
    unknown = lambda why, near=(): Wording("unknown", (), "CHECK: the words of this date are not known", (why,), near)  # noqa: E731
    if h.lost:
        return unknown(f"{h.lost}. Look at {law.link}")
    if not law.code and h.texts and h.texts.get(day) is None:
        if law.published and day <= law.published:
            return Wording("not_yet_in_force", mark=f"NOT YET IN FORCE on this date: the act was published on {law.published}")
        return unknown(f"Légifrance has no text of {law.number} for {_iso(day)}{f', and the act was published on {_iso(law.published)}' if law.published else ''}: it had not started, or its first text is not kept. Read its rule on its own start in the Journal officiel, {SITE}/jorf/id/{law.id}")
    real = [r for r in h.rows.values() if r.real]
    if waits := [r for r in h.rows.values() if r.kind == "ENTIEREMENT_MODIF"]:
        return unknown(f"article {h.number} only changes other texts, and Légifrance gives no days or full words for it here: read it in the Journal officiel, {SITE}/jorf/id/{law.id}", tuple(h.read(r) for r in waits[:1]))
    before = max((r for r in real if r.ends <= day), key=lambda r: r.ends, default=None)
    after = min((r for r in real if r.begins > day), key=lambda r: r.begins, default=None)
    near = tuple(h.read(r) for r in (before, after) if r)
    for one in near:  # a version of the same article that the number did not find had another number then
        if other := next((v for v in one.versions if v.real and v.begins <= day < v.ends and v.id not in h.rows), None):
            had = h.read(other)
            if _key(had.number) != _key(h.number):
                return Wording("not_in_force", mark=f"NOT IN FORCE on this date: the provision had the number {had.number}", near=(replace(one, elsewhere=(f"{law.title} - art. {had.number}", *one.elsewhere)),))
            return unknown(f"Légifrance lists a version of {h.number} for {_iso(day)} ({other.id}) that its search does not know: look at {had.link(law.code)}", near)
    if before and before.state in _OVER:
        return Wording("not_in_force", mark=f"NOT IN FORCE on this date: {_OVER[before.state]} from {before.ends}", near=near)
    if before and before.state in _HOLDS and before.ends <= today:
        return Wording("not_in_force", mark=f"NOT IN FORCE on this date: it ended on {before.ends}", near=near)
    if before:
        return unknown(f"Légifrance ends a version of {h.number} on {_iso(before.ends)} as changed, and has none that holds on {_iso(day)}: look at {near[0].link(law.code)}", near)
    if after and after.begins == NEVER:
        return Wording("not_yet_in_force", mark="NOT YET IN FORCE on this date: the provision has no day of its start yet", near=near)
    if after and (near[0].links or law.code and day < law.began or not law.code):
        return Wording("not_yet_in_force", mark=f"NOT YET IN FORCE on this date: the provision started on {after.begins}", near=near)
    if after:
        return unknown(f"the first version of {h.number} that Légifrance has starts on {_iso(after.begins)} and names no act that made it, so an older one can be missing. For {_iso(day)} look in the Journal officiel of the time", near)
    if not law.code and h.texts.get(day):
        return Wording("not_in_force", mark="NOT IN FORCE on this date: the act has no such provision in the version of this date")
    return Wording("not_in_force", mark="NOT IN FORCE on this date: no version was ever in force")


def wording(h: History, day: str) -> Wording:
    law = h.law
    held = [r for r in h.rows.values() if r.real and r.begins <= day < r.ends]
    units = [h.read(r) for r in held]
    if h.cid:
        units = [u for u in units if u.cid == h.cid]
    if not units:
        return _none(h, day)
    unread = [h.lost] if h.lost else []
    for u in units:
        page = u.link(law.code)
        if u.row.begins != h.rows[u.id].begins or u.row.ends != h.rows[u.id].ends or _key(u.number) != _key(h.number) and not h.cid or u.text not in ("", law.id):
            unread.append(f"Légifrance says two things on the days, the number or the act of {u.id}: look at {page}")
        if u.row.state not in _KNOWN:
            unread.append(f"{u.label} has a state that this program does not know ({u.row.state}): look at {page}")
        if u.row.state == "MODIFIE" and u.row.ends == NEVER:
            unread.append(f"Légifrance marks the words of {u.label} from {_iso(u.row.begins)} as changed and gives no last day for them: look at {page}")
        if u.row.state == "ANNULE":
            unread.append(f"a court annulled {u.label} on {_iso(u.row.ends)}, and an annulment mostly counts from the beginning: the words of {_iso(day)} may never have been law. Read the decision, named at {page}")
        if u.odd:
            unread.append(f"the text of {u.label} has marks that this program does not know ({u.odd}): read it at {page}")
        if not u.lines:
            unread.append(f"Légifrance gives no words of {u.label}: look at {page}")
    for cid in {u.cid for u in units}:
        if len(same := [u for u in units if u.cid == cid]) > 1:
            unread.append(f"Légifrance has {len(same)} versions of {same[0].label} in force on {_iso(day)}, {', '.join(f'{u.id} from {_iso(u.row.begins)}' for u in same)}: one of them has a wrong last day. Look at {same[0].link(law.code)}")
    if law.over and law.over <= day:
        unread.append(f"Légifrance says that {law.number} ended on {_iso(law.over)}, and still has words of {h.number} in force on {_iso(day)}: look at {law.link}")
    return Wording("not_in_force" if all(u.gone for u in units) else "in_force", tuple(units), unread=tuple(dict.fromkeys(unread)))


def _pid(u: Article, several: bool) -> str:
    return u.id if several or not u.number else re.sub(r"[^\w*.-]+", "-", u.number).strip("-") or u.id


def printed(u: Article, marks: Iterable[str], several: bool = False) -> str:
    title = u.where.replace("[", "(").replace("]", ")")
    return "\n".join([heading(f"{_pid(u, several)} — {u.label}{f': {title}' if title else ''}", marks), *((NO_WORDS,) if u.gone or not u.lines else u.lines), *([""] if u.notes else []), *(_NOTE + n for n in u.notes)])


def _marks(u: Article, several: int) -> list[str]:
    if u.gone:
        return ["NOT IN FORCE on this date: repealed"]
    return [*([f"CHECK: the act has {several} provisions of this number"] if several > 1 else []), *(["CHECK: annulled by a court later"] if u.row.state == "ANNULE" else []), f"in force since {u.row.begins}"]


def _shown(h: History, w: Wording, day: str) -> str:
    if not w.units:
        words = f"[the words of {_iso(day)} are not known]" if w.unread else NO_WORDS
        return f"{heading(f'{re.sub(r'[^\w*.-]+', '-', h.number)} — {h.number}', [w.mark])}\n{words}"
    return "\n\n".join(printed(u, _marks(u, len(w.units)), len(w.units) > 1) for u in w.units)


def _plain(w: Wording) -> str:
    return "\n\n".join("\n".join(u.lines) for u in w.units if not u.gone)


def _hints(law: Law, u: Article, today: str) -> tuple[list[str], bool]:
    """(what a reader has to judge beside these words, whether one of them can send a case to other words)."""
    out, timed = [], False
    said = " ".join(u.notes)
    if _TIMED.search(said):
        out.append(f"a note of Légifrance on {u.label}, printed below its words, speaks of when they, or a change of them, count. A note is not the law: read the act that it names")
        timed = True
    if _COURT.search(said):
        out.append(f"a note of Légifrance on {u.label}, printed below its words, names a decision of a court on them: read that decision")
        timed = True
    if said and not timed:
        out.append(f"Légifrance has a note on {u.label}, printed below its words: look whether it touches your case")
    if u.row.ends > today and (u.row.ends != NEVER or u.row.state == "ABROGE_DIFF"):
        out.append(f"the words of {u.label} already have an end: {'on a day that is not fixed yet' if u.row.ends == NEVER else _iso(u.row.ends)}")
    for v in sorted((v for v in u.versions if v.real and v.begins > today), key=lambda v: v.begins):
        out.append(f"Légifrance already has other words of {u.label} that start on {_iso(v.begins)} ({v.id})")
    if any(v.begins == NEVER and v.state == "VIGUEUR_DIFF" for v in u.versions):  # it has no day at all, so it is not `real`
        out.append(f"Légifrance already has other words of {u.label} that wait for an event: the day of their start is open")
    if IMAGE in u.said:
        out.append(f"{u.label} holds pictures or formulas that were not read: look at them on {u.link(law.code)}")
    return out, timed


# ---------------- the acts that changed an article ----------------


def _changes(u: Article) -> list[tuple[By, Link]]:
    """The acts that made or ended these words. The day is that of the version: the one in the list of links can be the day of publication."""
    begun = min((v.begins for v in (u.row, *u.versions) if v.real), default=u.row.begins)
    return [(By(f"fr/{x.act}", x.name, u.row.ends if x.ends else begun if x.first else u.row.begins, f"{SITE}/jorf/id/{x.act}"), x) for x in u.links]


def _speaking(lines: tuple[str, ...]) -> list[str]:
    """The parts I, II, III ... of an article that say from when something counts, without the new words that it writes into other laws."""
    own = _QUOTED.sub(lambda m: "«»" + "\n" * m[0].count("\n"), "\n".join(lines)).split("\n")
    starts = sorted({0, *(n for n, line in enumerate(lines) if _BLOCK.match(line))})
    out: list[str] = []
    for start, end in zip(starts, [*starts[1:], len(lines)]):
        if _SPEAKS.search(" ".join(own[start:end])):
            out += [line if words.strip(" «»;.,") else _LEFT_OUT for line, words in zip(lines[start:end], own[start:end])]
        else:
            out.append(_LEFT_OUT)
    return [line for n, line in enumerate(out) if line != _LEFT_OUT or n and out[n - 1] != _LEFT_OUT] if any(line != _LEFT_OUT for line in out) else []


def _about(changed: set[str], h: History) -> Callable[[list[str]], bool]:
    """Whether an article of a changing act that did not make the change itself is about it all the same: it speaks of the whole act, of the article that made
    the change, of the changed provision, or of older cases without naming another text."""
    numbers = "|".join(map(re.escape, sorted(changed)))
    named = re.compile(rf"\barticles? [^.;]{{0,80}}(?<![\w-])(?:{numbers})(?![\w-]| (?:du code|de la constitution|de la loi|de l'ordonnance|du décret))", re.I) if changed else None
    m = re.fullmatch(r"([LRDA]O?)(\*?)(\d.*)", h.number)
    own = re.compile(rf"\b{m[1]}\.? ?\*? ?{re.escape(m[3])}(?![\w-])", re.I) if m else None
    act = found[1] if not h.law.code and (found := re.search(r"n[°º] ?(\d+-\d+)", h.law.title)) else ""

    def about(lines: list[str]) -> bool:
        words = " ".join(lines)
        spans = [(int(a), int(b)) for a, b in re.findall(r"\barticles? (\d+)(?:er)? à (\d+)\b", words, re.I)]
        return bool(
            any(_OF_THE_ACT.search(line) for line in lines) or named and named.search(words) or own and own.search(words) or any(a <= int(n) <= b for a, b in spans for n in changed if n.isdigit())
            or any(_OLDER.search(line) and (act and act in line or not _ITSELF.search(line)) for line in lines)
        )

    return about


def rules(by: By, changed: set[str], h: History) -> tuple[list[Article], list[str]] | None:
    """(what a changing act says on its start and on older cases, the numbers of its other articles that speak of time). None when it could not
    be read. The act is read as it was published: the consolidated text leaves out what an article did to others."""
    answer = _ask("/consult/jorf", by.id.removeprefix("fr/"), textCid=by.id.removeprefix("fr/"))
    every = units_of(answer) if answer else []
    if not any(u.lines for u in every):
        return None
    about = _about(changed, h)
    out, others = [], []
    for u in every:
        if not (told := _speaking(u.lines)):
            continue
        if _key(u.number) in map(_key, changed) or not changed or about(_QUOTED.sub("«»", "\n".join(told)).split("\n")):
            out.append(replace(u, lines=tuple(told), notes=()))
        elif not re.match(r"[LRDA]", u.number):  # those are of a code that the act publishes as its annex
            others.append(u.number or "without a number")
    return out, others


def _own_rules(h: History, days: list[str]) -> list[Article]:
    """The articles of the act itself on its start and on older cases, but not those compared."""
    answer = next((h.texts[day] for day in reversed(days) if h.texts.get(day)), None) if h.texts else None
    if not answer:
        return []
    first, recent = days[0], str(int(days[0]) - LONG_RECENT)
    said = [u for u in units_of(answer) if u.id not in h.rows and u.row.kind != "ENTIEREMENT_MODIF" and u.row.state in _HOLDS and not u.gone and _SPEAKS.search(u.said)]
    return [replace(u, notes=()) for u in said if (h.law.published or "0") > recent or any(day > first for day in applicable.rule_dates(u.said, "fr"))]


# ---------------- the commands ----------------


_BEHIND = "Légifrance does not say how soon it takes in a new act: a change published in the last days can be missing"


def _article_asked(law: Law, a: argparse.Namespace) -> str:
    asked = a.article or law.asked
    if not asked and a.cmd == "applicable":
        die("which provision? For example `fazan law fr applicable \"Code civil\" --article 1240 --event contract=2020-01-01`", EXIT_USAGE, tool=TOOL)
    return asked


def _absent(h: History, found: Iterable[Wording]) -> None:
    if not h.rows and not any(w.unread for w in found):
        die(f"{h.law.number} ({h.law.title}) has no article {h.number} {'by the search of Légifrance' if h.law.code else 'in the versions of these dates'}. Articles of a code have the letter of their part, as in L3121-27 or R421-1. Look at {h.law.link}", EXIT_NOT_FOUND, tool=TOOL)


def _moved(found: dict[str, Wording]) -> str:
    """The other numbers of the rule, when the number stands for something else, or for nothing, on one of the days."""
    sets = {day: {x for u in (*w.units, *w.near) for x in u.elsewhere} for day, w in found.items()}
    if all(w.units for w in found.values()) and len({frozenset(s) for s in sets.values()}) < 2:
        return ""
    return ", ".join(sorted(set().union(*sets.values())))


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    _law.refuse_to_come(max(days.values()))
    law = open_law(a.id)
    asked = _article_asked(law, a)
    order = sorted(set(days.values()))
    first, last, today = order[0], order[-1], _law._today8()
    h = history(law, asked, order)
    found = {day: wording(h, day) for day in order}
    _absent(h, found.values())
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(_shown(h, w, day), []).append(day)
    body: list[str] = []
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name, d in days.items() if d == day), "", words, ""]
    gaps: dict[str, bool] = {told: True for w in found.values() for told in w.unread}
    units = {u.id: u for w in found.values() for u in w.units}
    timed = False
    for u in units.values():
        hints, late = _hints(law, u, today)
        gaps |= {told: False for told in hints if told not in gaps}
        timed = timed or late
    if any(len({u.cid for u in w.units}) > 1 for w in found.values()):
        ways = "; ".join(f"{u.id} under {u.where!r}" for u in units.values())
        gaps[f"{law.number} has several provisions with the number {h.number}: say which one is about your case, by giving `--article` its identifier: {ways}"] = True
    if moved := _moved(found):
        gaps[f"Légifrance connects {h.number} with other numbers: {moved}. On another date the same rule can stand there, and this number can stand for another rule: compare those too"] = False
    if law.others and (first < law.began or law.over):
        gaps[f"there are other codes with this name: {', '.join(law.others)}. For a date on which {law.title} was not in force compare those"] = False
    if any(IMAGE in u.said for u in units.values()) and len(units) > 1:
        gaps[f"{h.number} holds pictures or formulas that were not read: compare them on {law.link}"] = True

    # The versions between the dates, for the acts that made them.
    every = {r.id: r for r in h.rows.values()} | {v.id: v for u in units.values() for v in u.versions}
    between = sorted((r for r in every.values() if r.real and first < r.begins <= last and r.id not in units), key=lambda r: r.begins)
    passed = [h.read(r) for r in between[-MAX_BETWEEN:]]
    if between[:-MAX_BETWEEN]:
        gaps[f"Légifrance has {len(between)} more versions of {h.number} between the dates, and only the newest {MAX_BETWEEN} were read: an act that changed it before {_iso(between[-MAX_BETWEEN].begins)} can be missing here. Look at {law.link}"] = False
    plains = {(w.state, _plain(w)) for w in found.values()}
    if len(plains) == 1 and (odd := [u for u in passed if not u.gone and u.said not in {x.said for x in units.values()}]):
        gaps[f"between the dates {h.number} had other words: {', '.join(f'from {_iso(u.row.begins)} to {_iso(u.row.ends)} ({u.id})' for u in odd)}. Look whether a fact of the case falls there"] = False

    changes = [(by, x) for u in (*units.values(), *passed, *(n for w in found.values() for n in w.near)) for by, x in _changes(u) if by.day <= last]
    named: dict[str, By] = {}
    changed: dict[str, set[str]] = {}
    for by, x in changes:
        named[by.id] = max(by, named.get(by.id, by), key=lambda b: b.day)
        changed.setdefault(by.id, set()).update({x.article} - {""})
    recent = str(int(first) - LONG_RECENT)
    near = sorted((b for b in named.values() if b.day > recent), key=lambda b: b.day, reverse=True)
    unread = len(plains) == 1  # equal words prove little while the rules of an act that changed them are not known
    held: list[tuple[By, list[Article]]] = []
    also: list[str] = []
    for by in near[:MAX_RULES]:
        got = rules(by, changed[by.id], h)
        rest = f"{', '.join(got[1][:SHOWN_OTHERS])}{' and more' if len(got[1]) > SHOWN_OTHERS else ''}" if got and got[1] else ""
        if got and got[0]:
            held.append((by, got[0]))
            if rest:
                also.append(f"{by.name} has other articles that speak of time and do not seem to be about this change: {rest}. They stand at {by.page}")
        elif got is None:
            gaps[f"{by.name}, which changed the provision, could not be read here: open {by.page}"] = unread
        else:
            gaps[f"{by.name}, which changed the provision, shows no rule on its start or on older cases that a program can connect with this change{f'; its articles {rest} speak of time' if rest else ''}: open {by.page}"] = False
    if near[MAX_RULES:]:
        gaps[f"these acts, which changed the provision, were not read: {'; '.join(b.name for b in near[MAX_RULES:])}"] = unread
    if own := _own_rules(h, order):
        held.append((By(law.number, law.title, law.published), own))
    states = {w.state for w in found.values()}
    if len(plains) > 1 and states == {"in_force"} and not any(first < b.day for b in named.values()):
        gaps["the words differ, and Légifrance names no act that changed them between these dates: look at the difference, and for the act that made it"] = False
    if len(plains) == 1 and states == {"in_force"}:
        for u in sorted({u.id: u for u in (*units.values(), *passed)}.values(), key=lambda u: u.row.begins):
            if first < u.row.begins <= last and u.said in {x.said for x in units.values()} and not (u.links and all(x.moves for x in u.links)):
                gaps[f"Légifrance starts a new version of {u.label} on {_iso(u.row.begins)} with the same words as before: look at both on {u.link(law.code)}, and at the act that changed something"] = True
    if any(not w.units or any(u.row.ends > today for u in w.units) for w in found.values()):
        gaps[_BEHIND] = False
    end = next((u for w in reversed(found.values()) for u in (*w.units, *w.near)), None)
    label = " / ".join(dict.fromkeys(u.label for u in units.values())) or h.number
    label = label if len(label) < 120 else h.number
    when = end.answer.when[:10] if end and end.answer else ""
    return applicable.Comparison(
        act=law.number,
        article=label,
        title=f"{law.title}, {label}",
        body=[*body, RULES, "", *(line for by, said in held for line in (f"## {by.id}: {by.name}", "", *(part for u in said for part in (printed(u, []), ""))))],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len(plains) > 1,
        changing_acts=[{"id": by.id, "rules": len(said)} for by, said in held],
        gaps=gaps,
        source_url=end.answer.url if end and end.answer else law.link,
        citation_url=end.link(law.code) if end else law.link,
        recent=[by.id for by, _ in held],
        own={"official": True},
        rule_days=(NEVER,) if timed else (),
        notes=[
            *([f"The text was read on {when}, from Légifrance"] if when else []),
            "The day in a heading is the one on which Légifrance starts these words. Which facts they cover is for the act that made the change to say, and sometimes only that act says it: its rules stand below, as they were published, where a program could find them",
            *also,
            *(["Transitional provisions inside the code itself were not looked for"] if law.code else []),
        ],
    )


def _facts(a: argparse.Namespace, law: Law, day: str, *, label: str, state: str, body: str, told: list[str], lacks: list[str], failed: bool, link: str, answer: Answer | None) -> None:
    for line in (*told, *lacks, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {law.number}: {line}", tool=TOOL)
    told = [*told, *lacks]
    when = answer.when if answer else now_iso()
    head = [
        f"# {law.title}{f', {label}' if label else ''}", "", f"- **Act:** `{law.number}`", f"- **Citation URL:** {link}", f"- **Text of:** {_iso(day)}", f"- **Source:** {_law.CREDITS['fr']}",
        f"- **Read on:** {when[:10]}, from Légifrance", *(f"- **WARNING:** {t}" for t in told),
    ]
    write_artifact(
        a.out, safe_filename(f"{law.number}{f'_{a.article or law.asked}' if label else ''}_asof_{day}.md"), "\n".join([*head, "", "---", "", body]) + "\n",
        kind="law", source_url=answer.url if answer else law.link, retrieved_at=when, source_bytes=answer.body if answer else None, citation_url=link, version_or_as_of=day,
        extra={"id": law.number, "jurisdiction": "fr", "official": True, "article": label or None, "act_status": state, "gaps": told, **completeness(may_lack=lacks, failed=failed)},
    )


def _text(a: argparse.Namespace) -> None:
    day, today = _law.day_asked(a.as_of), _law._today8()
    law = open_law(a.id)
    if asked := _article_asked(law, a):
        h = history(law, asked, [day])
        w = wording(h, day)
        _absent(h, [w])
        if w.unread and not w.units:
            die(w.unread[0], EXIT_UPSTREAM, tool=TOOL)
        hints = [told for u in w.units for told in _hints(law, u, today)[0]]
        if len({u.cid for u in w.units}) > 1:
            hints.append(f"{law.number} has several provisions with the number {h.number}: say which one is about your case. `--article` takes the identifier of one: {'; '.join(f'{u.id} under {u.where!r}' for u in w.units)}")
        if not w.units and (moved := _moved({day: w})):
            hints.append(f"Légifrance connects {h.number} with other numbers: {moved}. On another date the same rule can stand there")
        one = next(iter((*w.units, *w.near)), None)
        if not w.units or any(u.row.ends > today for u in w.units):
            hints.append(_BEHIND)
        return _facts(
            a, law, day, label=" / ".join(dict.fromkeys(u.label for u in w.units)) or h.number, state=w.state, body=_shown(h, w, day), told=list(w.unread), lacks=list(dict.fromkeys(hints)), failed=bool(w.unread),
            link=one.link(law.code, day if w.units else "") if one else law.link, answer=one.answer if one else h.texts.get(day) if h.texts else None,
        )
    answer = text_on(law, day)
    if not answer:
        early = law.published and day <= law.published or law.code and day < law.began
        die(f"{law.number}: Légifrance has no text of {law.title} for {_iso(day)}. " + (f"It is not that old: see {law.link}" if early else f"It had not started, or its first text is not kept: look at {law.link}"), EXIT_NOT_FOUND if early else EXIT_UPSTREAM, tool=TOOL)
        return
    units = [u for u in units_of(answer) if u.row.real or u.row.kind == "ENTIEREMENT_MODIF"]
    count: dict[str, int] = {}
    for u in units:
        count[_pid(u, False)] = count.get(_pid(u, False), 0) + 1

    def marks(u: Article) -> list[str]:
        if u.row.kind == "ENTIEREMENT_MODIF":
            return ["CHECK: only changes other texts, and its words are in the Journal officiel"]
        if not u.row.begins <= day < u.row.ends:
            return ["NOT YET IN FORCE on this date" if u.row.begins > day else f"NOT IN FORCE on this date: {_OVER.get(u.row.state, 'ended')} from {u.row.ends}"]
        return [*([ALONE] if u.odd or not u.lines or u.row.state not in _HOLDS | {"MODIFIE"} or _hints(law, u, today)[1] else []), *_marks(u, 1)]

    over = law.over and law.over <= day
    notes = [f"a note of Légifrance on the act as a whole, which is not the law: {line}" for line in _notes(answer.said.get("nota"))] if not law.code else []
    if not units and not over:
        die(f"Légifrance has no words of {law.title} for {_iso(day)}: look at {law.link}", EXIT_UPSTREAM, tool=TOOL)
    _facts(
        a, law, day, label="", state="not_in_force" if over else "in_force", body="\n\n".join(printed(u, marks(u), count[_pid(u, False)] > 1) for u in units) or NO_WORDS,
        told=[], lacks=[*notes, _BEHIND] if day_of(answer.said.get("dateFinVersion")) > today else notes, failed=False, link=law.link + (_iso(day) if day != today else ""), answer=answer,
    )


def search(query: str) -> list[dict[str, str]]:
    m = re.fullmatch(r"(?:(\D+?) ?(?:n[°ºo.]* ?)?)?(\d{2}(?:\d\d)?-\d{1,5})(?: .*)?", query, re.I)
    out = []
    if m:
        answer = _search("LODA_ETAT", _criteria(("NUM", "EXACTE", m[2])), [], FOUND, "DEFAUT")
    else:
        words = set(_slug(query).split("-"))
        out = [{"id": c.number, "title": c.title, "status": f"ended on {_iso(c.over)}" if c.over else "in force", "citation_url": c.link} for c in sorted(codes(), key=lambda c: (bool(c.over), len(c.title))) if words <= set(_slug(c.title).split("-"))]
        answer = _search("LODA_ETAT", _criteria(("TITLE", "TOUS_LES_MOTS_DANS_UN_CHAMP", query)), [], FOUND, "DEFAUT")
    found = _acts(answer)
    # The acts themselves before the many that only carry out or change them.
    found.sort(key=lambda f: (f.state not in _HOLDS, not f.nature.startswith(("LOI", "ORDONNANCE", "CONSTITUTION"))))
    out += [
        {"id": f"fr/{f.id}", "title": f.title, "status": "in force" if f.state in _HOLDS else f.state.lower(), "citation_url": Law(f.id, "", False).link} for f in {f.id: f for f in found}.values()
    ]
    total = int(answer.said.get("totalResultNumber") or 0)
    if total > len(found):
        info(f"Légifrance found {total} acts and gave the first {len(found)}: add a word when yours is not there", tool=TOOL)
    return out


def _find(a: argparse.Namespace) -> None:
    query = _flat(a.query)
    if not any(c.isalnum() for c in query):
        die("write one or more words of the title", EXIT_USAGE, tool=TOOL)
    rows = search(query)
    if not rows:
        die(f"No code, act, decree or order that Légifrance keeps in a consolidated text has {query!r} in its title or number", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def add_parser(top: Any) -> None:
    c = PLACES["fr"]
    sub = top.add_parser("fr", help=f"Codes, laws and decrees of France from Légifrance, each article as it stood on a day (needs a free pair of keys, {' and '.join(KEYS)})").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a code or an act by the French words of its title, or an act by its number")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=_find)
    names = f"\"Code civil\", \"loi n° 89-462\", {c.example}, or an address on legifrance.gouv.fr"
    p = sub.add_parser("text", help="An article, or a whole text, as it stood on a day")
    p.add_argument("id", help=names)
    p.add_argument("--article", help="its number, such as 1240, L3121-27, \"6 nonies\", or its identifier LEGIARTI...")
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares an article on dated events and prints what the acts that changed it say on their start and on older cases", comparison)
    p.add_argument("id", help=names)
    p.add_argument("--article", help="its number, such as 1240, L3121-27, \"6 nonies\", or its identifier LEGIARTI...")
