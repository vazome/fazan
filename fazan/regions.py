"""Parts of a country with laws of their own, other than the US states: a canton, a province, a Land, an Australian state. One row
for each. It imports nothing of Fazan, since `act` knows the numbers of laws by it.

One module reads all the regions of a country that it knows: `fazan law au-qld search|text|applicable`. A new region of a kind the
module knows needs a row here and what the module says; a new country needs the module too. `tests/test_countries.py` says what else."""
from __future__ import annotations

from dataclasses import dataclass
import re
from urllib.parse import unquote


@dataclass(frozen=True)
class Region:
    """It has the fields of `act.Country` too, so that both can stand in `act.PLACES`."""

    code: str  # au-qld: the code of the country, a dash, and a short name of the region
    name: str  # as people write it, and no other place in `act.PLACES` has
    module: str  # of Fazan, for all regions of the country that are read the same way: "au_states"
    form: str  # of the number of a law behind "au-qld/", as a regular expression without groups that have a name
    example: str  # the number of a law, as `fazan compare` takes it
    article: str  # and one of its provisions, as people write it
    hosts: tuple[str, ...]  # where its official texts come from, each with a dot before it
    credit: str  # what the publisher asks for in a copy: docs/source-terms.md
    language: str  # of the titles that `fazan search --in` looks through
    addresses: tuple[str, ...] = ()  # of a law on the official site: regular expressions with (?P<id>), and (?P<provision>) where it names one
    capitals: bool | None = None  # True: letters in a number are capitals; False: small; None: kept as they were written
    titled: bool = False  # the number is the title of the law in small letters with dashes, and its addresses write the title in other ways
    points: bool = False  # its addresses write 631_1 for the number 631.1


def _canton(code: str, name: str, example: str, article: str, host: str, credit: str, language: str, www: bool = False, form: str = r"\d+[a-z]?(?:\.\d+)*[a-z]?(?:-[A-Z]?\d+)?", capitals: bool | None = None, told: str = "") -> Region:
    """A canton whose collection runs on LexWork, where all addresses look the same."""
    site = ("(?:www.)?" if www else "") + re.escape(host)
    return Region(
        code, name, "ch_cantons", form, f"{code}/{example}", article, (f".{host}",), f"{credit} (https://{'www.' if www else ''}{host}).{told}", language,
        (rf"https?://{site}/(?:app|api)/(?:de|fr|it|rm)/texts_of_law/(?P<id>{form})(?:/versions/\d+)?/?(?:[?#].*)?", rf"https?://{site}/data/(?P<id>{form})(?:/(?:de|fr|it|rm))?/?"), capitals,
    )


# Kept by country, so that two people who add regions do not write in the same place.
AUSTRALIA: tuple[Region, ...] = (
    Region(
        "au-qld", "Queensland", "au_states", r"(?:act|sl)-\d{4}-\w+", "au-qld/act-2008-073", "57", (".legislation.qld.gov.au",),
        "Based on content from the Queensland Legislation website, CC BY 4.0, © State of Queensland. For the latest information on Queensland Government legislation please go to https://www.legislation.qld.gov.au.", "English",
        (r"https?://www\.legislation\.qld\.gov\.au/view/(?:whole/)?(?:html|xml|pdf)/(?:inforce|repealed)/[\w-]+/(?P<id>(?:act|sl)-\d{4}-\w+)(?:/lh)?(?P<provision>#[^\s#]+)?",), False,
    ),
    Region(
        "au-tas", "Tasmania", "au_states", r"(?:act|sr)-\d{4}-\w+", "au-tas/act-1997-082", "20", (".legislation.tas.gov.au",),
        "Based on material from the Tasmanian Legislation website, CC BY 4.0, © State of Tasmania. For the latest information on Tasmanian Government legislation please go to www.legislation.tas.gov.au.", "English",
        (r"https?://www\.legislation\.tas\.gov\.au/view/(?:whole/)?(?:html|xml|pdf)/(?:inforce|repealed)/[\w-]+/(?P<id>(?:act|sr)-\d{4}-\w+)(?:/lh)?(?P<provision>#[^\s#]+)?",), False,
    ),
    Region(
        "au-sa", "South Australia", "au_states", r"[ar]/[a-z0-9]+(?:-[a-z0-9]+)*", "au-sa/a/residential-tenancies-act-1995", "80", (".legislation.sa.gov.au",),
        "Based on content from the South Australian Legislation website, CC BY 4.0, © State of South Australia. For the latest information on South Australian Government legislation, please go to www.legislation.sa.gov.au. "
        "Despite any headers, footers or other markings, this legislation is NOT published under the Legislation Revision and Publication Act 2002. To access legislation that is published under the Legislation Revision and Publication Act 2002, please go to www.legislation.sa.gov.au.", "English",
        (r"https?://www\.legislation\.sa\.gov\.au/lz\?path=(?:/|%2F)c(?:/|%2F)(?P<id>[ar](?:/|%2F)[^#&]+)", r"https?://www\.legislation\.sa\.gov\.au/_legislation-documents/lz/c/(?P<id>[ar]/[\w-]+)/\S*"), False, titled=True,
    ),
    Region(
        "au-wa", "Western Australia", "au_states", r"[as]\d{1,6}", "au-wa/a693", "30", (".legislation.wa.gov.au",),
        "Based on content from the Western Australian Legislation website, CC BY 4.0, © State of Western Australia. For the latest information on Western Australian legislation, visit www.legislation.wa.gov.au. The PDF is the official version.", "English",
        (r"https?://www\.legislation\.wa\.gov\.au/legislation/statutes\.nsf/law_(?P<id>[as]\d{1,6})(?:_[a-z]+)?\.html(?:&\S*)?",), False,
    ),
    Region(
        "au-nt", "Northern Territory", "au_states", r"[a-z0-9]+(?:-[a-z0-9]+)+", "au-nt/residential-tenancies-act-1999", "41", (".legislation.nt.gov.au",),
        "Copied from the Northern Territory legislation website (https://legislation.nt.gov.au). © Northern Territory of Australia. This is not an official version.", "English",
        (r"https?://legislation\.nt\.gov\.au/(?:en/)?Legislation/(?P<id>[a-z0-9]+(?:-[a-z0-9]+)+)/?(?:\?[^#\s]*)?",), False,
    ),
    Region(
        "au-vic", "Victoria", "au_states", r"(?:acts|statutory-rules)/[a-z0-9]+(?:-[a-z0-9]+)*", "au-vic/acts/residential-tenancies-act-1997", "31", (".legislation.vic.gov.au",),
        "Victorian legislation (https://www.legislation.vic.gov.au). © State of Victoria, all rights reserved: a copy for personal use only. This is not an authorised version, which is the PDF on that site.", "English",
        (r"https?://www\.legislation\.vic\.gov\.au/(?:in-force|repealed-revoked)/(?P<id>(?:acts|statutory-rules)/[a-z0-9]+(?:-[a-z0-9]+)*)(?:/\d+[A-Za-z]*)?/?(?:[?#]\S*)?",), False,
    ),
)
SWITZERLAND: tuple[Region, ...] = (
    Region(
        "ch-zh", "Zürich", "ch_cantons", r"\d{1,3}(?:\.\d+)*", "ch-zh/631.1", "26", (".zh.ch",), "Zürcher Gesetzessammlung (LS), Staatskanzlei des Kantons Zürich (https://www.zh.ch).", "German",
        (
            r"https?://www\.zh\.ch/de/politik-staat/gesetze-beschluesse/gesetzessammlung/zhlex-ls/erlass-(?P<id>\d+(?:_\d+)*)-\d{4}_\d\d_\d\d-[\d_]*-\d{3}\.html(?:[?#].*)?",
            r"https?://www\.zhlex\.zh\.ch/Erlass\.html\?Open&Ordnr=(?P<id>\d+(?:\.\d+)*)(?:,.*)?",
        ), points=True,
    ),
    _canton("ch-be", "Bern", "661.11", "20", "belex.sites.be.ch", "BELEX, Staatskanzlei des Kantons Bern", "German or French", www=True),
    _canton("ch-ag", "Aargau", "651.100", "45", "gesetzessammlungen.ag.ch", "Systematische Sammlung des Aargauischen Rechts (SAR), Kanton Aargau", "German"),
    _canton("ch-bs", "Basel-Stadt", "640.100", "19", "gesetzessammlung.bs.ch", "Systematische Gesetzessammlung des Kantons Basel-Stadt", "German", www=True, form=r"(?:[A-Z]{3}-)?\d+(?:\.\d+)*(?:\.?[A-Z])?"),
    _canton("ch-bl", "Basel-Landschaft", "331", "62", "bl.clex.ch", "Systematische Gesetzessammlung des Kantons Basel-Landschaft (SGS)", "German"),
    _canton("ch-sg", "St. Gallen", "811.1", "45", "gesetzessammlung.sg.ch", "Gesetzessammlung des Kantons St.Gallen (sGS)", "German", www=True),
    _canton("ch-gl", "Glarus", "VI-C.1.1", "34", "gesetze.gl.ch", "Gesetzessammlung des Kantons Glarus (GS)", "German", form=r"[IVX]+-[A-Z](?:\.\d+)+", capitals=True),
    _canton("ch-gr", "Graubünden", "720.000", "36", "gr-lex.gr.ch", "Bündner Rechtsbuch (BR), Kanton Graubünden", "German or Italian", www=True, told=" It has no legal effect: only the text published in the Kantonsamtsblatt counts."),
    _canton("ch-lu", "Luzern", "620", "42", "srl.lu.ch", "Systematische Rechtssammlung des Kantons Luzern (SRL)", "German"),
    _canton("ch-so", "Solothurn", "614.11", "43", "bgs.so.ch", "Bereinigte Gesetzessammlung des Kantons Solothurn (BGS)", "German"),
    _canton("ch-tg", "Thurgau", "640.1", "34", "rechtsbuch.tg.ch", "Thurgauer Rechtsbuch (RB), Kanton Thurgau", "German", www=True),
    _canton("ch-vs", "Valais", "642.1", "29", "lex.vs.ch", "Systematische Gesetzessammlung des Kantons Wallis (SGS)", "German or French"),
    _canton("ch-fr", "Fribourg", "631.1", "36", "bdlf.fr.ch", "BDLF, Datenbank der freiburgischen Gesetzgebung (SGF)", "German or French", told=" Where the two differ, the text in the Amtliche Sammlung (ASF) counts."),
    _canton("ch-ar", "Appenzell Ausserrhoden", "621.11", "35", "ar.clex.ch", "Bereinigte Gesetzessammlung des Kantons Appenzell Ausserrhoden (bGS)", "German"),
    _canton("ch-ai", "Appenzell Innerrhoden", "640.000", "35", "ai.clex.ch", "Gesetzessammlung des Kantons Appenzell Innerrhoden (GS)", "German"),
    _canton("ch-zg", "Zug", "632.1", "30", "bgs.zg.ch", "Bereinigte Gesetzessammlung des Kantons Zug (BGS)", "German"),
    _canton("ch-sh", "Schaffhausen", "641.100", "35", "rechtsbuch.sh.ch", "Schaffhauser Rechtsbuch (SHR), Kanton Schaffhausen", "German"),
    _canton("ch-nw", "Nidwalden", "521.1", "35", "gesetze.nw.ch", "Nidwaldner Gesetzessammlung (NG), Kanton Nidwalden", "German"),
    _canton("ch-ow", "Obwalden", "641.4", "35", "gdb.ow.ch", "Gesetzesdatenbank des Kantons Obwalden (GDB)", "German", told=" Only the acts in the chronological collection count."),
    _canton("ch-ur", "Uri", "3.2211", "45", "rechtsbuch.ur.ch", "Urner Rechtsbuch (RB), Kanton Uri", "German"),
    Region(
        "ch-ge", "Genève", "ch_ge", r"[a-z]\d{1,2}_\d{2}(?:p\d+)?", "ch-ge/i4_05", "42", (".silgeneve.ch",),
        "Recueil systématique de la législation genevoise (rs/GE), SIL Genève, Chancellerie d'Etat de la République et canton de Genève (https://silgeneve.ch). Only the text published in the Feuille d'avis officielle counts.", "French",
        (r"https?://(?:www\.)?silgeneve\.ch/legis/(?:data|program/books/rsg/(?:htm|pdf))/rsg_(?P<id>[a-z]\d{1,2}_\d{2}(?:p\d+)?)\.(?:htm|pdf)(?:\?[^#\s]*)?(?:#\S*)?",), False,
    ),
)
CANADA: tuple[Region, ...] = (
    Region(
        "ca-on", "Ontario", "ca_provinces", r"\d\d[a-z]\d{2,3}[a-z]?\d?|\d{6}", "ca-on/06r17", "49.1", (".ontario.ca",),
        "© King's Printer for Ontario, e-Laws (https://www.ontario.ca/laws). This is not an official version of the law.", "English",
        (r"https?://(?:www\.)?ontario\.ca/laws/(?:statute|regulation)/(?P<id>\d\d[a-z]\d{2,3}[a-z]?\d?|\d{6})(?:[?#]\S*)?",), capitals=False,
    ),
    Region(
        "ca-bc", "British Columbia", "ca_provinces", r"\d{5}", "ca-bc/02078", "49", (".bclaws.gov.bc.ca",),
        "These materials contain information that has been derived from information originally made available by the Province of British Columbia at: http://www.bclaws.gov.bc.ca and this information is being used in accordance with the King's Printer Licence – British Columbia available at: https://www.bclaws.gov.bc.ca/standards/Licence.html. They have not, however, been produced in affiliation with, or with the endorsement of, the Province of British Columbia and THESE MATERIALS ARE NOT AN OFFICIAL VERSION.", "English",
        (r"https?://(?:www\.)?bclaws\.(?:gov\.bc\.)?ca/civix/document/id/complete/statreg/(?P<id>\d{5})_\d\d\w*(?:/xml)?(?:#(?:section(?P<provision>[\d.]+))?)?",),
    ),
    Region(
        "ca-mb", "Manitoba", "ca_provinces", r"[a-z]\d{1,3}(?:-\d{1,2})?", "ca-mb/r119", "29.1", (".web2.gov.mb.ca",),
        "Contains information from the Manitoba government, licensed under the OpenMB Information and Data Use Licence (Manitoba.ca/OpenMB). Manitoba Laws (https://web2.gov.mb.ca/laws). This is not an official version of the law.", "English",
        (r"https?://web2\.gov\.mb\.ca/laws/statutes/ccsm/(?P<id>[a-z]\d{1,3}(?:-\d{1,2})?)\.php(?:\?[^#\s]*)?(?:#(?P<provision>\d[\d.]*)?\S*)?",), capitals=False,
    ),
)
AUSTRIA: tuple[Region, ...] = tuple(
    Region(
        code, name, "at_states", r"\d{8}", f"{code}/{number}", article, (".ris.bka.gv.at", ".data.bka.gv.at"),
        f"Rechtsinformationssystem des Bundes (RIS), Bundeskanzleramt der Republik Österreich (https://www.ris.bka.gv.at), CC BY 4.0. Law of the state {german}. The consolidated text is informative: only the gazette of the state (Landesgesetzblatt) is authentic.",
        "German", (rf"https?://(?:www\.|ogd\.)?ris\.bka\.gv\.at/GeltendeFassung\.wxe\?(?=[^#]*\bAbfrage={page}\b)(?:[^&#]*&)*Gesetzesnummer=(?P<id>\d{{8}})(?:&[^#]*)?",),
    )
    # `page` is what RIS calls the state in the addresses of its laws. The numbers of laws repeat from state to state.
    for code, name, german, page, number, article in (
        ("at-wien", "Vienna", "Wien", "LrW", "20000006", "63"),
        ("at-noe", "Lower Austria", "Niederösterreich", "LrNO", "20001079", "14"),
        ("at-ooe", "Upper Austria", "Oberösterreich", "LrOO", "10000411", "24"),
        ("at-sbg", "Salzburg", "Salzburg", "LrSbg", "10000930", "4"),
        ("at-tirol", "Tyrol", "Tirol", "LrT", "20000911", "28"),
        ("at-vbg", "Vorarlberg", "Vorarlberg", "LrVbg", "20000734", "18"),
        ("at-stmk", "Styria", "Steiermark", "LrStmk", "20000070", "19"),
        ("at-ktn", "Carinthia", "Kärnten", "LrK", "10000201", "7"),
        ("at-bgld", "Burgenland", "Burgenland", "LrBgld", "10000504", "21"),
    )
)
GERMANY: tuple[Region, ...] = (
    Region(
        "de-nw", "Nordrhein-Westfalen", "de_laender", r"\d{3,6}", "de-nw/32203", "§ 6", (".recht.nrw.de",), "RECHT.NRW.DE, Ministerium des Innern des Landes Nordrhein-Westfalen (https://recht.nrw.de). Only the text in the gazette is official.", "German",
        (r"https?://recht\.nrw\.de/taxonomy/term/(?P<id>\d{3,6})/?",),
    ),
    Region(
        "de-sn", "Sachsen", "de_laender", r"\d{1,6}", "de-sn/1779", "§ 6", (".revosax.sachsen.de",), "REVOSax Landesrecht Sachsen, Sächsische Staatskanzlei (https://www.revosax.sachsen.de).", "German",
        (r"https?://(?:www\.)?revosax\.sachsen\.de/vorschrift/(?P<id>\d{1,6})(?:[.-][\w%.-]*)?(?:#\w*)?",),
    ),
    Region(
        "de-by", "Bayern", "de_by", r"[A-Za-z0-9_]+", "de-by/BayPrG", "Art. 10", (".gesetze-bayern.de",), "BAYERN.RECHT, Bayerische Staatskanzlei (https://www.gesetze-bayern.de). Not the official text: only the gazette counts.", "German",
        (r"https?://(?:www\.)?gesetze-bayern\.de/Content/Document/(?P<id>[A-Za-z0-9_]+)(?:-\w+)?(?:/true)?/?",),
    ),
)

REGIONS = {r.code: r for r in (*AUSTRALIA, *CANADA, *SWITZERLAND, *AUSTRIA, *GERMANY)}


def named(text: str) -> tuple[str, str, str] | None:
    """(code, number with the code before it, provision) of a law of a region, by its number or its address. None: no form known here."""
    text = text.strip()
    for r in REGIONS.values():
        for form in (rf"{r.code}/(?P<id>{r.form})(?P<provision>#[^\s#]+)?", *r.addresses):
            if found := re.fullmatch(form, text, re.I):
                if r.titled:
                    kind, _, title = unquote(found["id"]).replace("+", " ").partition("/")
                    return r.code, f"{r.code}/{kind.lower()}/{re.sub(r'[^a-z0-9]+', '-', re.sub("['’]", '', title.lower())).strip('-')}", ""
                number = found["id"].replace("_", ".") if r.points else found["id"] if r.capitals is None else found["id"].upper() if r.capitals else found["id"].lower()
                return r.code, f"{r.code}/{number}", found.groupdict().get("provision") or ""
    return None
