"""The pages of Justel, the consolidated law of Belgium, read for `fazan/be.py`: nothing is fetched here.

A page holds the whole act. Under each article the editors note who changed it, from which day, and as which change of the act
("032" is the 32nd): the archived version before that change has the number 031. An archived page also ends with a table of all
changes up to it: the articles, and the day until which the older words held.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property, lru_cache
import html
import re

from fazan._law import dates_in

_ANCHOR = re.compile(r"<A NAME='([^']*)'", re.I)
_TAGS = re.compile(r"</?(?:a|b|br|center|div|em|font|h\d|i|li|ol|p|pre|small|span|strong|sub|sup|table|tbody|td|th|thead|tr|u|ul)\b[^<>]*>", re.I)
_IN, _OUT = "\x03", "\x04"  # around the small red number of a note
_CHANGED = re.compile(r"<([^<>]*\d{4}[^<>]*)>")
_COMMENT = re.compile(r"\((?:NOTE|NOTA|Erratum)\b[^()]*(?:\([^()]*(?:\([^()]*\)[^()]*)*\)[^()]*)*\)", re.I)
_PICTURE = re.compile(r"\((?:image|tableau|carte|formul|figure|annexe|beeld|tabel|kaart|bijlage)[^()]*(?:non repris|raisons techniques|technische redenen|niet opgenomen|M\.B\.|B\.S\.)[^()]*\)", re.I)
_FUTURE = re.compile(r"[\s_.]*(?:DROIT[ _]FUTUR|TOEKOMSTIG[ _]RECHT)[\s.]*", re.I)
_PLACE = re.compile(r"_((?:REGION|COMMUNAUTE|VLAAMS|WAALS|BRUSSEL|GEMEENSCHAP|GEWEST)[^.]*)", re.I)
_START = r"(?:En vigueur|Inwerkingtreding|ED|IWT)\s*:?\s*"
_DAY = r"(\d\d)[-.](\d\d)[-.](\d{4})"
GONE = re.compile(r"abrog|opgehev|supprim", re.I)
_OPEN = re.compile(r"ind[ée]termin|onbepaald|à déterminer|te bepalen", re.I)


def _days(text: str) -> list[str]:
    return [f"{y}{m}{d}" for d, m, y in re.findall(rf"(?<!\d){_DAY}(?!\d)", text)]


def squeezed(number: str) -> str:
    """VII.147/20 for a table that writes it "VII147/20", and 1 for "1er"."""
    return re.sub(r"[\W_]", "", re.sub(r"(?<=\d)er\b", "", number)).upper()


@dataclass(frozen=True)
class Note:
    """What the editors say of one change: "<L 2013-12-21/23, art. 3, 009; En vigueur : 31-05-2014>"."""

    text: str

    @cached_property
    def act(self) -> str:
        """The file number of the changing act, 2013-12-21/23."""
        named = re.search(r"\d{4}-\d\d-\d\d/\d+", self.text)
        return named[0] if named else ""

    @cached_property
    def made(self) -> str:
        return self.act[:10].replace("-", "") or next(iter(_days(self.text)), "")

    @property
    def is_change(self) -> bool:
        return bool(self.made) and not re.match(r"\s*(?:NOT[EA]\b|Erratum)", self.text, re.I)

    @cached_property
    def number(self) -> int | None:
        told = re.search(rf"[,;]\s*(\d{{3,4}})\s*[;,][\s\d;]*{_START}", self.text, re.I)
        return int(told[1]) if told else None

    @cached_property
    def _said(self) -> str:
        return (re.split(_START, self.text, maxsplit=1, flags=re.I) + [""])[1]

    @cached_property
    def starts(self) -> str:
        """The first day of these words, "" when it is not told or still open."""
        told = re.match(rf"\s*\[?{_DAY}", self._said)
        if not told:
            return ""
        moved = re.search(rf"(?:date modifiée en|datum vervangen in)\s*{_DAY}", self._said)
        d, m, y = (moved or told).groups()
        return y + m + d

    @cached_property
    def open(self) -> bool:
        return bool(_OPEN.search(self.text))

    @cached_property
    def other_days(self) -> list[str]:
        """Further starts, for a part of the change."""
        return [d for d in _days(re.sub(r"\([^()]*\)", "", self._said)) if d != self.starts]

    @cached_property
    def ends(self) -> str:
        """The last day of a change made for a time."""
        told = re.search(rf"(?:Abrogé|Opgeheven|jusqu'au|tot(?: en met)?|expire le)\s*:?\s*{_DAY}", self._said, re.I)
        return "".join(reversed(told.groups())) if told else ""

    def late(self, day: str) -> bool:
        """Whether the change had not begun on a day, as far as its first start goes."""
        return self.is_change and (self.starts > day if self.starts else self.open or self.made > day)


def _repaired(pair: re.Match[str]) -> str:
    """One letter that an archived page shows as two: "Ã©" for "é"."""
    try:
        return pair[0].encode("cp1252").decode("utf-8")
    except UnicodeError:
        return pair[0]


def _plain(source: str) -> str:
    """The text of a piece of a page, a line for each line. The number of a note stands between two signs of its own."""
    source = re.sub("[ÂÃ][\x80-\xff€-™ŒœŠšŸŽžƒˆ˜]", _repaired, source)
    source = re.sub(r"<a href=#t title='.*?'>(?=<span)", "", source.replace("&LT;", "&lt;").replace("&GT;", "&gt;"), flags=re.S)
    source = re.sub(r"<sup>\s*(?:<[^<>]*>\s*)*<font color=red>(.*?)</font>.*?</sup>", lambda n: _IN + re.sub(r"<[^<>]*>", "", n[1]) + _OUT, source, flags=re.S | re.I)
    source = re.sub(r"\s+", " ", source)
    source = re.sub(r"</t[dh]>\s*(?=<t[dh])", " | ", source, flags=re.I)
    source = re.sub(r"<(?:br|/?p|/tr|/?table|/?div)\b[^<>]*>", "\n", source, flags=re.I)
    return html.unescape(_TAGS.sub("", source))


@dataclass(frozen=True)
class Unit:
    """One article or annex as a page prints it."""

    name: str  # VI.47, 1385bis, N1
    place: str  # the region or community whose text it is
    future: bool  # printed apart as "droit futur"
    title: str
    lines: tuple[str, ...]
    notes: tuple[Note, ...]
    comments: tuple[str, ...]  # what else the editors wrote
    later: tuple[str, ...]  # words the page itself calls future law
    pictures: bool
    headings: tuple[str, ...] = ()

    @property
    def id(self) -> str:
        return re.sub(r"\s+", "_", "_".join(filter(None, [f"art_{self.name}", self.place, "future" if self.future else ""])))

    @property
    def label(self) -> str:
        return f"Art. {self.name}" + (f" ({self.place})" if self.place else "") + (" (droit futur)" if self.future else "")

    @property
    def changes(self) -> list[Note]:
        return [n for n in self.notes if n.is_change and not (n.open and self.later)]

    @property
    def empty(self) -> bool:
        return not re.search(r"\w", re.sub(r"\b(?:abrogée?s?|opgeheven|supprimée?s?)\b", "", " ".join(self.lines), flags=re.I))


@lru_cache(maxsize=20000)
def _named(anchor: str) -> tuple[str, str, bool]:
    """(number, region, whether it is future law) of an anchor such as "Art.1714_REGION_WALLONNE" or "Art.XI_97.DROIT_FUTUR"."""
    name = re.sub(r"^Art\.?\s*", "", anchor)
    future, name = bool(_FUTURE.search(name)), _FUTURE.sub("", name)
    place = _PLACE.search(name)
    number = re.sub(r"(?<=\d)er$", "", _PLACE.sub("", name).replace("_", ".").strip(" ."))
    where = place[1].replace("_", " ").strip().capitalize() if place else ""
    for bare, written in (("Region", "Région"), ("bruxelles-capitale", "Bruxelles-Capitale"), ("Communaute", "Communauté"), ("francaise", "française")):
        where = where.replace(bare, written)
    return number, where, future


def _unit(anchor: str, source: str, headings: tuple[str, ...] = ()) -> Unit:
    number, place, future = _named(anchor)
    source = re.sub(r"^<A NAME='[^']*'[^<>]*>.*?</A>\s*(?:<A HREF=[^<>]*>.*?</A>)?", "", source, count=1, flags=re.S | re.I)
    text = re.sub(rf"^\s*{re.escape(re.sub(r'^Art[.]?', '', anchor).strip(' .'))}(?=[\s.])", "", _plain(source)).lstrip(" .\xa0")
    text, *rest = re.split(r"\n\s*-{6,}\s*(?=\n|$)", text)  # the notes stand below the line
    below = "\n".join(rest)
    inline = _CHANGED.findall(text)
    notes = [Note(" ".join(n.split())) for n in (*inline, *_CHANGED.findall(below))]
    comments = [" ".join(c.split()).strip("()") for c in (*_COMMENT.findall(text), *_COMMENT.findall(_CHANGED.sub("", below)))]
    pictures = [" ".join(p.split()) for p in _PICTURE.findall(text)]
    text = _PICTURE.sub("[IMAGE: see the page]", _COMMENT.sub("", _CHANGED.sub("", text)))
    if unread := re.search(r"\((?:NOTE|NOTA)\b.*|<[^<>]*\d{4}.*", text, re.S):  # brackets that do not close
        comments.append("UNCLEAR: " + " ".join(unread[0].split()))
        text = text[: unread.start()]
    kept = "\x05"  # "[...]" stands for words that were taken out
    text = re.sub(rf"\[\s*{_IN}[^{_OUT}]*{_OUT}\s*(?:\.{{3}}|…)\s*\]\s*{_IN}[^{_OUT}]*{_OUT}|\[\s*(?:\.{{3}}|…)\s*\]", kept, text)
    text = re.sub(rf"\[\s*{_IN}[^{_OUT}]*{_OUT}\s?|\]\s*{_IN}[^{_OUT}]*{_OUT}|{_IN}[^{_OUT}]*{_OUT}", "", text)
    if inline:
        text = re.sub(r"[\[\]]", "", text.replace("[IMAGE: see the page]", "\x06")).replace("\x06", "[IMAGE: see the page]")
    lines = [" ".join(line.split()) for line in text.replace(kept, "[...]").split("\n")]
    lines = [re.sub(r"^[.\s]+(?=[^.\s])", "", line) for line in lines if line]
    comments += [line for line in lines if re.match(r"NOT[EA]\s*:", line)]
    lines = [re.sub(r";\s*\.$", ";", line) for line in lines if not re.match(r"NOT[EA]\s*:", line)]
    cut = next((i for i, line in enumerate(lines) if _FUTURE.fullmatch(line)), len(lines))
    lines, later = lines[:cut], lines[cut + 1 :]
    title = ""
    if len(lines) > 1 and len(lines[0]) < 150 and re.match(r"[^\W\d_]", lines[0]) and not re.search(r"[.:;,\]]$", lines[0]):
        title, lines = lines[0], lines[1:]
    return Unit(number, place, future, title, tuple(lines), tuple(dict.fromkeys(notes)), tuple(dict.fromkeys(comments)), tuple(later), bool(pictures), headings)


@dataclass(frozen=True)
class Change:
    """A row of the tables of changes. In an archived page: which version it ended, and until when each article held."""

    made: str
    published: str
    kind: str  # Loi, Décret ...
    parts: tuple[tuple[str, str], ...]  # (articles as they are listed, last day excluded: "" when it is open or not told)
    archive: int | None = None


@dataclass(frozen=True)
class Page:
    source: str
    url: str
    retrieved: str
    body: bytes
    archive: int = 0  # 0: today's page

    @cached_property
    def _head(self) -> str:
        return self.source[max(self.source.find('id="list-title-1"'), 0) : max(self.source.find('id="inhoud"'), 0)]

    def _field(self, *names: str) -> str:
        """What the page says beside a name in bold, "Entrée en vigueur :"."""
        found = re.search(rf"<strong>\s*(?:{'|'.join(names)})\s*:?\s*</strong>(.*?)(?=<strong>|<p>|</div>)", html.unescape(self._head), re.S | re.I)
        return " ".join(re.sub(r"<[^<>]*>", " ", found[1]).split()) if found else ""

    @cached_property
    def numac(self) -> str:
        found = re.search(r'<span class="tag">\s*(\w+)', self._head)
        return found[1].upper() if found else ""

    @cached_property
    def _named(self) -> str:
        found = re.search(r'<p class="list-item--title">(.*?)</p>', self._head, re.S)
        return " ".join(_plain(found[1]).split()) if found else ""

    @property
    def title(self) -> str:
        return " ".join(re.sub(r"\((?:Intitulé|Opschrift)[^()]*(?:\([^()]*\)[^()]*)*\)", "", _COMMENT.sub("", self._named)).split())

    @property
    def title_notes(self) -> list[str]:
        return [" ".join(c.split()).strip("()") for c in _COMMENT.findall(self._named)]

    @property
    def file_number(self) -> str:
        """2013022819, from "Dossier numéro: 2013-02-28/19"."""
        return re.sub(r"\D", "", self._field("Dossier numéro", "Dossiernummer"))

    @property
    def published(self) -> str:
        return next(iter(dates_in(self._field("Publication", "Publicatie"))), "")

    @property
    def start(self) -> str:
        """What the page says of the entry into force, as it is written."""
        return self._field("Entrée en vigueur", "Inwerkingtreding")

    @property
    def archives(self) -> int:
        """How many older versions there are."""
        found = re.search(r"[?&]arch=(\d+)[^>]*>\s*\d+\s+(?:versions? archiv|gearchiveerde)", self._head)
        return int(found[1]) if found else 0

    @property
    def archived_since(self) -> str:
        found = re.search(rf"(?:versions antérieures à partir du|vroegere versies vanaf)\s*{_DAY}", self._named)
        return "".join(reversed(found.groups())) if found else ""

    @property
    def address(self) -> str:
        found = re.search(r'id="link-text"[^>]*href="([^"]+)"', self.source)
        return found[1] if found else self.url

    @cached_property
    def _pieces(self) -> list[tuple[str, str]]:
        """(name of the anchor, source up to the next one) of the text, headings too."""
        begin = self.source.find('id="text"')
        end = self.source.find("<h2", begin + 1)
        text = self.source[begin : end if end > 0 else len(self.source)] if begin > 0 else ""
        marks = [(m[1], m.start()) for m in _ANCHOR.finditer(text)]
        return [(name, text[at:until]) for (name, at), until in zip(marks, [*(at for _, at in marks[1:]), len(text)])]

    @cached_property
    def order(self) -> list[str]:
        """The articles in their order, as `squeezed` writes them."""
        return list(dict.fromkeys(squeezed(_named(name)[0]) for name, _ in self._pieces if name.startswith("Art")))

    @cached_property
    def _index(self) -> dict[str, list[tuple[str, str]]]:
        out: dict[str, list[tuple[str, str]]] = {}
        for name, source in self._pieces:
            if name.startswith("Art"):
                out.setdefault(_named(name)[0].upper(), []).append((name, source))
        return out

    def find(self, number: str, place: str = "") -> list[Unit]:
        """The article: several when regions have texts of their own, or when two bear the number."""
        found = [_unit(name, source) for name, source in self._index.get(number.upper(), ())]
        words = [w[:6] for w in re.findall(r"\w{5,}", place.lower()) if not w.startswith(("région", "region", "gewest"))]
        found = [u for u in found if not words or any(w in u.place.lower() for w in words)]
        return [u for u in found if not u.future] or found

    def future(self, number: str) -> list[Unit]:
        return [_unit(name, source) for name, source in self._index.get(number.upper(), ()) if _named(name)[2]]

    @cached_property
    def units(self) -> list[Unit]:
        """Every article, each with the headings it stands under."""
        out: list[Unit] = []
        above: list[tuple[int, str]] = []
        for name, source in self._pieces:
            if name.startswith("Art"):
                out.append(_unit(name, source, tuple(words for _, words in above)))
                continue
            words = " ".join(re.sub(rf"{_IN}[^{_OUT}]*{_OUT}", "", _CHANGED.sub("", _plain(source).split("-----")[0])).split())
            level = next((i for i, form in enumerate((r"part|deel", r"li[vb]|boek", r"tit", r"cha|hoo", r"sec|afd", r"sou|ond")) if re.match(form, words, re.I)), 0)
            above = [*(a for a in above if a[0] < level), (level, words)]
        return out

    @cached_property
    def _place(self) -> dict[str, int]:
        return {name: at for at, name in enumerate(self.order)}

    def listed(self, articles: str) -> set[str]:
        """The articles that a table names: "VI.1-VI.128***XV.83,1°"."""
        place = self._place
        out: set[str] = set()
        for part in re.split(r"\*+|[;,]", articles):
            part = re.sub(r"^\s*Art\w*\.?\s*(?=[\dIVXLN])", "", part).strip()
            if not part or re.match(r"§|L\d|al\b|\d+\s*°", part):
                continue
            if squeezed(part) in place:
                out.add(squeezed(part))
                continue
            for cut in re.finditer("-", part):
                first, last = squeezed(part[: cut.start()]), squeezed(part[cut.end() :])
                if first in place and last in place:
                    out |= set(self.order[place[first] : place[last] + 1])
                    break
            else:
                out.add(squeezed(part))
        return out

    @cached_property
    def ended(self) -> list[Change]:
        """The changes up to this archived version, newest first; the first one ended it."""
        begin = self.source.find('id="sw_roi"')
        table = self.source[begin : self.source.find('id="list-link-lien_1"', begin)] if begin > 0 else ""
        out = []
        for n, part in enumerate(re.split(r"(?:Modifi&eacute; par|Gewijzigd door|Gewijzigd bij)", table)[1:]):
            text = re.sub(r"[ \xa0]+", " ", _plain(part))
            days = _days(text.split("Art.")[0])
            held = re.findall(r"(?:Art\.|^\s*\*\*\*)\s*(.*?)\n\s*(?:En vigueur jusqu'au|Van kracht tot|In werking tot|Geldig tot)[^\S\n]*(\S+)", text, re.S | re.M)
            older = re.search(r"[?&]arch=(\d+)", part)
            out.append(Change(days[0] if days else "", days[1] if len(days) > 1 else "", text.split()[0] if text.split() else "", tuple((a, next(iter(_days(d)), "")) for a, d in held), int(older[1]) if older and n else self.archive))
        return out

    @cached_property
    def changed_by(self) -> list[Change]:
        """The acts that today's page lists as changing it, newest first, also those that have not begun."""
        begin = self.source.find('id="sw_ad"')
        table = self.source[begin : self.source.find('class="links', begin)] if begin > 0 else ""
        out = []
        table = re.split(r"(?:ENTR[EÉ]E EN VIGUEUR|INWERKINGTREDING) (?:PAR|DOOR|BIJ)", table)[0]  # below it: decrees that only set a start
        for part in re.sub(r"<[^<>]*$", "", table).split("<li>")[1:]:
            named, _, rest = part.partition("</li>")
            text, days = " ".join(_plain(named).split()), _days(_plain(named))
            out.append(Change(days[0] if days else "", days[1] if len(days) > 1 else "", re.split(r" (?:du|van) \d", text)[0], ((re.sub(r"(?:Articles? modifiés?|Gewijzigde? artikels?|Gewijzigde artikelen)\s*:", ";", " ".join(_plain(rest).split())), ""),)))
        return out
