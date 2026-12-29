"""Decisions of the courts of Belgium, from Juportal: `fazan law courts text be ...`. A person has to search there."""
from __future__ import annotations

import re

from lxml import html as lxml_html

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, RETRIEVED_AT, cached_get, die, info
from fazan.const_courts import BELOW, OWN, TOOL, UNMARKED, Court, Decision, Page, _absent, _joined, day_in, lines_of
from fazan.passages import note

BE = "https://juportal.be/content/"
BE_COURT = "Belgian case law database Juportal"
BE_ECLI = r"ECLI:BE:[A-Z0-9]{2,8}:\d{4}:[A-Z]{2,5}\.[0-9A-Z]+(?:\.[0-9A-Z]+)*"
BE_ADDRESS = rf"//(?:www\.)?juportal(?:\.just\.fgov)?\.be/content/({BE_ECLI}(?:/(?:NL|FR|DE))?)"
BE_NOTE = note("Juportal")
ADVICE = "## Advice of the advocate general, not the decision of the court (heading added by Fazan)"
_BE_TONGUES = {"nl": "Dutch", "fr": "French", "de": "German"}
# Whose words follow. The Court of Cassation prints the grounds of the party, with the judgment below, before its decision, and often the whole request after it.
# The Constitutional Court writes the views of the parties under A, its own under B.
_BE_THEIRS = re.compile(r"(?:[IVX]+\W+)?(?:(?:de |het |les? |la |das )?(?:(?:cassatie)?middel(?:en)?|(?:voorziening|moyens?|griefs?|grieven)(?: (?:de |en |in )?cassatie| de cassation)?)|(?:requête|pourvoi|mémoire)(?: en cassation)?|verzoekschrift|voorziening(?: in cassatie)?|kassationsmittel)\W*$|A\.1\b.*|-? ?A ?-?$", re.I)
_BE_OWN = re.compile(r"(?:[IVX]+\W+)?(?:(?:de )?(?:beslissing|beoordeling)(?: van het hof)?|la décision de la cour|(?:appréciation|décision)(?: de la cour)?|entscheidung des (?:gerichts)?hofe?s)\W*$|B\.1\b.*|-? ?B ?-?$", re.I)
_BE_SIGNED = re.compile(r"(?:Dit arrest is gewezen|Aldus (?:geoordeeld|gewezen|uitgesproken)|Ainsi (?:jugé|rendu|prononcé))\b", re.I)


def _be_parse(asked: str) -> tuple[str, str] | None:
    """(the ECLI, the language asked for or "")."""
    text = m[1] if (m := re.search(BE_ADDRESS, asked, re.I)) else asked
    if m := re.fullmatch(rf"({BE_ECLI})(?:[/ ](NL|FR|DE))?", text, re.I):
        return m[1].upper(), (m[2] or "").lower()
    m = re.fullmatch(r"(?:https?://(?:\w+\.)?const-court\.be/|(?:(?:GwH|Grondwettelijk Hof|Cour constitutionnelle|C\. ?const\.)\b.{0,30}?)?(?:(?:arrest|arrêt) )?(?:n[r°o]\.? ?)?)0*(\d{1,3})/((?:19|20)\d\d)(?:\.pdf(?:\?lang=(nl|fr|de))?|[/ ](NL|FR|DE))?", text, re.I)
    return (f"ECLI:BE:GHCC:{m[2]}:ARR.{int(m[1]):03d}", (m[3] or m[4] or "").lower()) if m else None


def _be_speakers(lines: list[str], court: str) -> list[str]:
    """The lines of a decision of the Court of Cassation or the Constitutional Court, with a heading wherever another speaker begins."""
    out, now, signed = [], "", False
    for line in lines:
        then = now
        if _BE_SIGNED.match(line):
            signed = True
        elif len(line) < 90 or re.match(r"[AB]\.1\b", line):
            if _BE_THEIRS.match(line) and (court == "GHCC") == bool(re.match(r"-? ?A\b", line)):
                then = BELOW
            elif not signed and _BE_OWN.match(line) and (court == "GHCC") == bool(re.match(r"-? ?B\b", line)):
                then = OWN
        if then != now:
            out.append(then)
            now = then
        out.append(line)
    return out if OWN in out else [UNMARKED, *lines]


def _be_read(ref: tuple[str, str]) -> Decision:
    ecli, wish = ref
    url = f"{BE}{ecli}{f'/{wish.upper()}' if wish else ''}"
    status, body, headers, final = cached_get(url, timeout=45.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    if status == 404 and re.search(rb"ECLI number \S+ NOT FOUND", body):
        die(f"Juportal has no decision {ecli}. Each court chooses what it publishes there, so this does not show that there is none", EXIT_NOT_FOUND, tool=TOOL)
    doc = _law._html_doc(body, headers) if status == 200 and body.strip() else None
    boxes = {" ".join(b.xpath("string(./legend)").split()): b for b in doc.xpath("//fieldset")} if doc is not None else {}
    first = next(iter(boxes), "")
    if not re.search(r"\b(?:van|du|vom) .*\d{4}$", first):
        die(f"Juportal answered HTTP {status} without a page this command knows, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)
    cells = [[" ".join(td.text_content().split()) for td in tr.xpath("./td")] for tr in boxes[first].xpath(".//tr")]
    head = {c[0].rstrip(" :"): c[1] for c in cells if len(c) == 2}
    tongue = (doc.xpath("string(/html/@lang)") or "").lower()[:2]  # type: ignore[union-attr]
    if ecli not in map(str.upper, head.values()):
        _absent(BE_COURT, ecli, url, "its table names another number")
    if wish and tongue != wish:
        _absent(BE_COURT, ecli, url, f"it has no {_BE_TONGUES[wish]} text. Ask without a language")
    days = _law.dates_in(first)
    if not days:
        _absent(BE_COURT, ecli, url, "its heading gives no day")
    day = _law._iso_date(days[0])
    place = next((b for name, b in boxes.items() if re.match(r"(?:Tekst van|Texte d|Text de|Wortlaut)", name)), None)
    for part in place.xpath('./legend | .//p[.//a[contains(@href, "/JUPORTAwork/")]]') if place is not None else []:
        part.drop_tree()
    lines = [line for line in lines_of(place) if not re.fullmatch(r"_+", line)] if place is not None else []
    if not lines:
        _absent(BE_COURT, ecli, url, "it holds a summary and no text of the decision. The PDF on that page can hold it")
    court = " ".join(doc.xpath("string(//fieldset[1]/preceding-sibling::div[.//img][1])").split()) or ecli.split(":")[2]  # type: ignore[union-attr]
    code, kind = ecli.split(":")[2], ecli.split(":")[4].partition(".")[0]
    number = next((v for k, v in head.items() if re.search(r"r[oô]l|arr[eê]", k, re.I)), "")
    versions = next((v for k, v in head.items() if re.match(r"versi|fassung", k, re.I)), "")
    original = m[1].lower() if (m := re.search(r"origin\w* (NL|FR|DE)", versions, re.I)) else ""
    text = " ".join(lines)
    named = bool(number) and any(_joined(n) in _joined(text) for n in re.split(r"[,;] ?", number)) or ecli in text
    if not named:
        info(f"WARNING: the text does not name {number or ecli}: the number stands only in the table of the page", tool=TOOL)
    in_text = day in day_in(text)
    if not in_text:
        info(f"WARNING: the day {day} stands in the table of the page, and could not be read in the text of the decision", tool=TOOL)
    if original:
        info(f"WARNING: this is a translation. The original is {_BE_TONGUES.get(original, original)}: ask for \"{ecli} {original.upper()}\" and quote that", tool=TOOL)
    if kind == "CONC":
        lines = [ADVICE, *lines]
        info("WARNING: this is the advice of an advocate general, not the decision: never quote it as the court", tool=TOOL)
    else:
        lines = _be_speakers(lines, code) if code in ("GHCC", "CASS") else [UNMARKED, *lines]
        if UNMARKED in lines:
            info("WARNING: Fazan cannot tell in this decision where the court itself begins to speak: see whose words you quote", tool=TOOL)
        else:
            info(f"the decision also prints what the parties and the courts below said. Only what stands under \"{OWN[3:]}\" are the words of the deciding court", tool=TOOL)
    linked = " ".join(next((b for name, b in boxes.items() if re.match(r"(?:Gerelateerde|Publications? li|Publication\(s\)|Verbundene)", name)), lxml_html.fromstring("<p/>")).text_content().split())
    later = m[1].strip() if (m := re.search(r"(?:zie ook recenter|voir plus récemment|siehe neuer\w*) ?: ?((?:ECLI:[\w.:]+ ?)+)", linked, re.I)) else ""
    cited = m[1].strip() if (m := re.search(r"(?:geciteerd door|cité par|zitiert (?:von|durch)) ?: ?((?:ECLI:[\w.:]+ ?)+)", linked, re.I)) else ""
    if later:
        info(f"WARNING: Juportal points to a more recent decision on the same question: {later}. Read it before you rely on this one", tool=TOOL)
    notes = [f"{BE_NOTE}Summary: {' '.join(b.text_content().split()).removeprefix(name).strip()}" for name, b in boxes.items() if name.startswith(("Fiche", "Karte"))]
    notes += [f"{BE_NOTE}{what}: {found}" for what, found in (("More recent decision", later), ("Cited by", cited)) if found]
    return Decision(
        f"{ecli} {tongue.upper()}", day, first.partition(" van ")[0].partition(" du ")[0].partition(" vom ")[0], [f"## {court}, {number or ecli} ({ecli})", *lines, *notes], Page(body, headers[RETRIEVED_AT], final), f"{BE}{ecli}/{tongue.upper()}",
        fields={
            "court": court, "ecli": ecli, "file_numbers": number, "language": _BE_TONGUES.get(tongue, tongue), "translation_of": _BE_TONGUES.get(original), "identity": "confirmed" if named else "unconfirmed",
            "day_read_in": "text and table" if in_text else "table of the page",
            "told_later": [f"Juportal points to a more recent decision on the same question: {later}"] if later else [], "gaps": [f"this is a translation, and the original is {_BE_TONGUES.get(original, original)}: quote the original"] if original else [],
        },
    )


COURTS = {
    "be": Court(
        "Juportal (Belgium)", "Dutch, French or German", "not said: published by the courts and the Belgian justice ministry",
        "Juportal, FPS Justice, Belgium (https://juportal.be)", "Decisions are free of copyright in Belgium", "ECLI:BE:CASS:2020:ARR.20200109.1N.1", _be_parse, _be_read, None,
        "no search here, only reading by ECLI, or by number for the Constitutional Court (1/2024): the site asks for a person before it searches",
        by_hand="Juportal asks for a confirmation that you are no robot before it searches, so Fazan does not search there: ask the user to search at https://juportal.be/zoekmachine/zoekformulier, and read the decision here by its ECLI",
    ),
}
