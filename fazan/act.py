"""Which act a number names: whose law it is, how its source writes the number, which numbers mean the same act, and which
commands read it. A new country adds a row to `COUNTRIES`, and one to `_FORMS` with the form of its numbers and the rule that writes
them. A number in no form is unknown, and nothing is assumed about it."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Callable
import unicodedata
from urllib.parse import unquote

from fazan.regions import REGIONS, Region, named as named_in_a_region
from fazan.us_states_table import STATES, State, named as named_in_a_state

BOE = r"(?!DOUE-)[A-Z]{2,8}-[A-Za-z]-\d{4}-\d{1,6}"  # with the regional acts BOE consolidates, such as DOGC-f-2017-90456
# BOE lists EU acts under numbers of its own, and has no text of them that `fazan law` can read or compare.
EU_IN_BOE = re.compile(r"DOUE-[A-Z]-\d{4}-\d{1,6}", re.I)
EU_NUMBER = "is the number that BOE gives to an EU act: use its EU number (CELEX), such as 32019L0771. Find it with `fazan search --eu WORDS`"
_CELEX = r"\d{4}[A-Z]{1,2}\d{4}(?:\(\d+\))?"
_UK = r"[a-z]{3,5}/(?:\d{4}|[A-Z][A-Za-z0-9]*/[\w-]+)/\d+"  # ukpga/1988/50, or by the year of a reign before 1963: ukpga/Geo5/15-16/20. Two letters are the code of another country: pl/1974/141/25
_CFR_PART = r"\d+[a-z]?(?:-\d+[a-z]?)*"  # 541, 5b, 60-1
_CFR_REST = r"(?P<provision>\.[^\s/?#]+|(?:/[^/?#]+)*)"
_CA_REGULATION = r"(?P<set>SOR|DORS|SI|TR)[-/](?P<no>\d+-\d+[a-z]?)|(?:CRC-|C\.R\.C\.,?[ _]*ch?\._? ?)(?P<chapter>\d+)"
# The kinds of Portuguese act that go by number and year, and what their lasting addresses on data.dre.pt call them.
PT_ELI = {"lei": "lei", "decreto-lei": "dec-lei", "lei-organica": "leiorg", "decreto-regulamentar": "decregul", "decreto": "dec", "portaria": "port"}
_READ, _ALL = ("search", "text"), ("search", "text", "applicable")


@dataclass(frozen=True)
class Country:
    """A country whose law one module of the same name as its code reads: `fazan law <code> search|text|applicable`."""

    code: str
    name: str
    example: str  # the number of a law, as `fazan compare` takes it
    article: str  # and one of its provisions, as people write it
    hosts: tuple[str, ...]  # where its official texts come from, each with a dot before it
    credit: str  # what the publisher asks for in a copy: docs/source-terms.md
    language: str  # of the titles that `fazan search --in` looks through


# Spain and the EU are older than this list and have modules of their own shape.
COUNTRIES = {
    c.code: c
    for c in (
        Country(
            "be", "Belgium", "be/2013A11134", "VI.47", (".ejustice.just.fgov.be",),
            "Justel, Service public fédéral Justice of Belgium (https://www.ejustice.just.fgov.be). Consolidated text for information: only the Moniteur belge is authentic.", "French or Dutch",
        ),
        Country(
            "ch", "Switzerland", "ch/220", "329g", (".fedlex.admin.ch", ".fedlex.data.admin.ch"),
            "Fedlex, Federal Chancellery of Switzerland (https://www.fedlex.admin.ch). Dies ist keine amtliche Veröffentlichung. Massgebend ist allein die Veröffentlichung durch die Bundeskanzlei.", "German, French or Italian",
        ),
        Country(
            "at", "Austria", "at/10002531", "16", (".ris.bka.gv.at", ".data.bka.gv.at"),
            "Rechtsinformationssystem des Bundes (RIS), Bundeskanzleramt der Republik Österreich (https://www.ris.bka.gv.at), CC BY 4.0. The consolidated text is informative: only the gazette is authentic.", "German",
        ),
        Country(
            "uk", "United Kingdom", "ukpga/2015/15", "9", (".legislation.gov.uk",),
            "Contains public sector information licensed under the Open Government Licence v3.0 (https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)", "English",
        ),
        Country(
            "nl", "Netherlands", "BWBR0005290", "7:668a", (".repository.officiele-overheidspublicaties.nl", ".wetten.overheid.nl"),
            "Basiswettenbestand (https://wetten.overheid.nl), CC0 1.0. A consolidated text: the Staatsblad is the official publication.", "Dutch",
        ),
        Country(
            "us", "United States", "us/29/541", "541.600", (".ecfr.gov", ".federalregister.gov", ".uscode.house.gov", ".govinfo.gov"),
            "Statutes: United States Code, Office of the Law Revision Counsel of the U.S. House of Representatives (https://uscode.house.gov) and U.S. Government Publishing Office (https://www.govinfo.gov). "
            "Regulations: eCFR (https://www.ecfr.gov), Office of the Federal Register and U.S. Government Publishing Office, authoritative but unofficial. Federal law only.", "English",
        ),
        Country(
            "ca", "Canada", "ca/C-46", "347", (".laws-lois.justice.gc.ca",),
            "Department of Justice Canada (https://github.com/justicecanada/laws-lois-xml). Contains information licensed under the Open Government Licence – Canada (https://open.canada.ca/en/open-government-licence-canada). This is not an official version of the law. Federal law only.", "English",
        ),
        Country(
            "lu", "Luxembourg", "lu/code/travail", "L. 121-6", (".legilux.public.lu",),
            "Legilux, Ministère d'État, Service central de législation du Grand-Duché de Luxembourg (https://legilux.public.lu), CC BY 4.0. A consolidated text: the act itself is the one in the Journal officiel (Mémorial).", "French",
        ),
        Country(
            "pt", "Portugal", "pt/lei/7/2009", "366", (".diariodarepublica.pt",),
            "Diário da República, Imprensa Nacional-Casa da Moeda (https://diariodarepublica.pt). A consolidated text without legal value: only the act in the gazette counts.", "Portuguese",
        ),
        Country(
            "fi", "Finland", "fi/2001/55", "7:2", (".finlex.fi",),
            "Finlex, Ministry of Justice of Finland (https://www.finlex.fi), CC BY 4.0. The consolidated text is informative: the statute book has the authentic one.", "Finnish",
        ),
        Country(
            "ee", "Estonia", "ee/13198023", "29", (".riigiteataja.ee",),
            "Riigi Teataja, Ministry of Justice and Digital Affairs of Estonia (https://www.riigiteataja.ee), CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/).", "Estonian",
        ),
        Country(
            "cz", "Czechia", "cz/2012/89", "2235", (".opendata.eselpoint.gov.cz", ".e-sbirka.gov.cz"),
            "e-Sbírka, Ministerstvo vnitra ČR (https://e-sbirka.gov.cz): free of copyright, by its record in the Czech catalogue of open data. The text for a day is informative (informativní znění): only the published act is binding.", "Czech",
        ),
        Country(
            "lv", "Latvia", "lv/26019", "155", (".likumi.lv",),
            "Likumi.lv, official publisher Latvijas Vēstnesis (https://likumi.lv). Sistematizēti tiesību akti ir informatīvi. Pretrunu gadījumā vadās pēc oficiālās publikācijas: the text is for information, the published act counts.", "Latvian",
        ),
        Country(
            "sk", "Slovakia", "sk/2001/311", "13", (".slov-lex.sk",),
            "Slov-Lex, Ministerstvo spravodlivosti Slovenskej republiky (https://www.slov-lex.sk). Obsah zobrazeného právneho predpisu má informatívny charakter, právne záväzný obsah sa nachádza v pdf verzii právneho predpisu. (The text shown is informative: only the PDF version is binding.)", "Slovak",
        ),
        Country(
            "jp", "Japan", "jp/129AC0000000089", "4", (".laws.e-gov.go.jp",),
            "e-Gov法令検索, Digital Agency of Japan (https://laws.e-gov.go.jp), Public Data License 1.0 (https://www.digital.go.jp/resources/open_data/public_data_license_v1.0). A consolidated text, laid out again here: where it differs from the official gazette (官報), the gazette counts.", "Japanese",
        ),
        Country(
            "au", "Australia", "au/C2009A00028", "333E", (".legislation.gov.au",),
            "Based on content from the Federal Register of Legislation, CC BY 4.0. For the latest information on Australian Government law please go to https://www.legislation.gov.au. Only the PDF there is the authorised version. Federal law only.", "English",
        ),
        Country(
            "hk", "Hong Kong", "hk/486", "64", (".resource.data.one.gov.hk", ".elegislation.gov.hk"),
            "Hong Kong e-Legislation, Department of Justice, Government of the Hong Kong Special Administrative Region, which owns the data, through DATA.GOV.HK (https://data.gov.hk). Laid out again here. This is not the verified copy: that one is the PDF on https://www.elegislation.gov.hk. The Chinese text is equally authentic.", "English",
        ),
        Country(
            "tw", "Taiwan", "tw/N0030001", "24", (".law.moj.gov.tw",),
            "全國法規資料庫 (Laws & Regulations Database), Ministry of Justice of the Republic of China (Taiwan) (https://law.moj.gov.tw), Open Government Data License, version 1.0 (https://data.gov.tw/license). Laid out again here. Where the text differs from the one the authority promulgated, that one counts.", "Chinese",
        ),
        Country(
            "kr", "South Korea", "kr/001248", "6의3", (".law.go.kr",),
            "법제처 국가법령정보센터 (Korean Law Information Center, Ministry of Government Legislation, https://www.law.go.kr). Laid out again here, with the words unchanged: the act itself is the one in the official gazette (관보).", "Korean",
        ),
        Country(
            "ge", "Georgia", "ge/1155567", "24", (".matsne.gov.ge",),
            "საქართველოს საკანონმდებლო მაცნე (Legislative Herald of Georgia, https://matsne.gov.ge). A consolidated text, laid out again here: each act counts as it was published.", "Georgian",
        ),
        Country(
            "dk", "Denmark", "dk/2017/1002", "2 a", (".retsinformation.dk",),
            "Retsinformation, Civilstyrelsen (https://www.retsinformation.dk), free to use. The Danish state does not endorse this copy, which is laid out again here.", "Danish",
        ),
        Country(
            "am", "Armenia", "am/51", "113", (".arlis.am",),
            "ARLIS, Armenian Legal Information System, Ministry of Justice of the Republic of Armenia and Official Bulletin CJSC (https://www.arlis.am). Laid out again here: the text on the site counts.", "Armenian",
        ),
        Country(
            "no", "Norway", "no/lov/2005-06-17-62", "14-9", (".lovdata.no",),
            "Contains data under the Norwegian licence for Open Government data (NLOD) 2.0 (https://data.norge.no/nlod/en/2.0) distributed by Lovdata (https://lovdata.no). A consolidated text: the act itself is the one in Norsk Lovtidend.", "Norwegian",
        ),
        Country(
            "se", "Sweden", "se/1982:80", "7", (".data.riksdagen.se",),
            "Källa: Sveriges riksdag (https://data.riksdagen.se). The parliament's copy of the consolidated text of the government offices: only the act printed in Svensk författningssamling counts.", "Swedish",
        ),
        Country(
            "de", "Germany", "de/bgb", "573c", (".gesetze-im-internet.de",),
            "Gesetze im Internet, Bundesministerium der Justiz und für Verbraucherschutz and Bundesamt für Justiz (https://www.gesetze-im-internet.de). A consolidated text that is not official: the act itself is the one in the Bundesgesetzblatt. Federal law only.", "German",
        ),
        Country(
            "li", "Liechtenstein", "li/1921.015", "7", (".gesetze.li",),
            "Lilex, Rechtsdienst der Regierung des Fürstentums Liechtenstein (https://www.gesetze.li). Konsolidierte Rechtsvorschriften dienen ausschliesslich der Information und entfalten keine Rechtswirkung: only the act in the Landesgesetzblatt counts.", "German",
        ),
        Country(
            "cr", "Costa Rica", "cr/23655", "67", (".sinalevi.go.cr",),
            "Sistema Nacional de Legislación Vigente (SINALEVI), Procuraduría General de la República de Costa Rica (https://sinalevi.go.cr). A consolidated text: the act itself is the one in La Gaceta.", "Spanish",
        ),
        Country(
            "cl", "Chile", "cl/207436", "2", (".bcn.cl", ".leychile.cl"),
            "Ley Chile – Biblioteca del Congreso Nacional (https://www.bcn.cl/leychile). A consolidated text without the notes of the Library, laid out again here: the act itself is the one in the Diario Oficial.", "Spanish",
        ),
        Country(
            "mx", "Mexico", "mx/lft", "76", (".diputados.gob.mx",),
            "Cámara de Diputados del H. Congreso de la Unión, Leyes Federales Vigentes (https://www.diputados.gob.mx/LeyesBiblio/). A compilation for information only (sólo de carácter informativo): the act itself is the one in the Diario Oficial de la Federación. Federal law only.", "Spanish",
        ),
        Country(
            "ie", "Ireland", "ie/2004/act/27", "34", (".revisedacts.lawreform.ie", ".irishstatutebook.ie"),
            "Text of the acts: Houses of the Oireachtas, Oireachtas (Open Data) PSI Licence (https://www.irishstatutebook.ie). Notes and revision: Law Reform Commission (https://revisedacts.lawreform.ie), CC BY 4.0. An administrative consolidation: the act itself is the one that was passed.", "English",
        ),
        Country(
            "pl", "Poland", "pl/1974/141", "25", (".api.sejm.gov.pl", ".isap.sejm.gov.pl"),
            "Dziennik Ustaw, through the API of the Kancelaria Sejmu RP (https://api.sejm.gov.pl/eli). Consolidated texts (teksty jednolite), read from the PDFs and laid out again here: the PDF counts.", "Polish",
        ),
        Country(
            "tr", "Turkey", "tr/1.5.4857", "41", (".mevzuat.gov.tr",),
            "Mevzuat Bilgi Sistemi, T.C. Cumhurbaşkanlığı Hukuk ve Mevzuat Genel Müdürlüğü (https://www.mevzuat.gov.tr). A consolidated text: the act itself is the one in the Resmî Gazete.", "Turkish",
        ),
        Country(
            "fr", "France", "fr/LEGITEXT000006070721", "1240", (".legifrance.gouv.fr", ".api.piste.gouv.fr"),
            "Légifrance, Direction de l'information légale et administrative (DILA) (https://www.legifrance.gouv.fr), Licence Ouverte 2.0 (https://www.etalab.gouv.fr/licence-ouverte-open-licence). A consolidated text, laid out again here: only the signed PDF of the Journal officiel is binding.", "French",
        ),
        Country(
            "mc", "Monaco", "mc/loi/1963/03-16-729", "2", (".legimonaco.mc",),
            "Legimonaco, Direction des Affaires Juridiques, Gouvernement Princier de Monaco (https://legimonaco.mc). Reuse free of charge only. The consolidated text is for information: seule la version imprimée du Journal de Monaco fait foi.", "French",
        ),
        Country(
            "gi", "Gibraltar", "gi/employment-act-9", "64", (".gibraltarlaws.gov.gi",),
            "Laws of Gibraltar, HM Government of Gibraltar (https://www.gibraltarlaws.gov.gi). The text is for information: the authentic text is the one of the printed Gibraltar Gazette.", "English",
        ),
        Country(
            "mt", "Malta", "mt/cap/452", "36", (".legislation.mt",),
            "Laws of Malta, Office of the State Advocate (https://legislation.mt). © Office of the State Advocate.", "English",
        ),
    )
}
PLACES: dict[str, Country | State | Region] = {**COUNTRIES, **STATES, **REGIONS}  # the US states share the module `us_states`; a region names its module


@dataclass(frozen=True)
class _Form:
    """One way to write the number of an act, and the number that Fazan writes for it, which has to match a form of the same place again."""

    jurisdiction: str  # whose law
    source: str  # the subcommand of `fazan law`
    commands: tuple[str, ...]  # what it can do with the act
    written: Callable[[dict[str, str]], str]  # from the named parts of the pattern that were found
    pattern: re.Pattern[str]  # with (?P<provision>) where an address can name one


def _number(part: dict[str, str]) -> str:
    return part.get("id") or part.get("address") or part.get("eli") or part.get("cited") or ""


def _as(place: str, letters: Callable[[str], str] = str) -> Callable[[dict[str, str]], str]:
    """The number as it was found, behind the code of its place. letters: how its source writes them, as `str.upper`."""
    return lambda part: f"{place}/{letters(_number(part))}"


def _year_first(place: str) -> Callable[[dict[str, str]], str]:
    return lambda part: f"{place}/{part['year']}/{int(part['no'])}"


def _boe(part: dict[str, str]) -> str:
    number = part["id"].upper()  # BOE writes the letter of a regional act small
    return number if number.startswith("BOE-") else re.sub(r"-[A-Z]-", lambda letter: letter[0].lower(), number)


def _canada(part: dict[str, str]) -> str:
    """SOR and DORS, SI and TR are one collection in the two languages."""
    if part.get("act"):
        return f"ca/{part['act'].upper()}"
    if part.get("chapter"):
        return f"ca/CRC-{part['chapter']}"
    kind = part["set"].upper()
    return f"ca/{ {'DORS': 'SOR', 'TR': 'SI'}.get(kind, kind)}-{part['no'].lower()}"


def _portugal(part: dict[str, str]) -> str:
    kind, _, rest = _number(part).partition("/")
    rest = re.sub(r"/(\d\d)$", r"/19\1", rest.upper())  # acts were numbered with two digits of the year until 1999
    return f"pt/{next((name for name, code in PT_ELI.items() if code == kind.lower()), kind.lower())}/{rest}"


def _norway(part: dict[str, str]) -> str:
    number = _number(part)
    return f"no/{'lov' if number.lower().startswith('lov') else 'forskrift'}/{re.search(r'[0-9].*', number)[0].replace('/', '-')}"


def _korea(part: dict[str, str]) -> str:
    """A name goes without its spaces, as in the addresses of the site, and in whole syllables, however it was typed."""
    if part.get("version") or part.get("page"):
        return f"kr/mst-{part.get('version') or part['page']}"
    return "kr/" + re.sub(r"\s+", "", unicodedata.normalize("NFC", unquote(_number(part))))


def _liechtenstein(part: dict[str, str]) -> str:
    year, issue = re.fullmatch(r"\D*(\d{4})\D*(\d{1,3})\d*", _number(part)).groups()
    return f"li/{year}.{int(issue):03d}"


def _france(part: dict[str, str]) -> str:
    """Its identifier on Légifrance, the number of an act (fr/loi/89-462), or the name of a code (fr/code-du-travail)."""
    if part.get("no"):
        kind = part["kind"].lower().replace("é", "e").replace("ê", "e").replace(" ", "-")
        return f"fr/{kind}/{part['no'].replace('\u2011', '-')}"
    number = _number(part)
    return f"fr/{number.lower() if number[:4].lower() in ('code', 'livr') else number.upper()}"


# The first form that a text matches counts.
_FORMS = (
    _Form("es", "boe", _ALL, _boe, re.compile(rf"(?P<id>{BOE})", re.I)),
    _Form("eu", "eu", _ALL, lambda part: part["id"].upper(), re.compile(rf"(?P<id>[234]{_CELEX})", re.I)),  # an act as it was published
    # consolidated texts, corrigenda, judgments, proposals
    _Form("eu", "eu", _READ, lambda part: part["id"].upper(), re.compile(rf"(?P<id>0{_CELEX}(?:-\d{{8}})?|[1-9]\d{{4}}[A-Z]{{1,2}}\d{{3,4}}(?:\(\d+\))?(?:R\(\d+\))?)", re.I)),
    # Its numac (2013A11134), or the number of its file with its signs (2013-02-28/19): without them the two cannot be told apart.
    _Form("be", "be", _ALL, _as("be", str.upper), re.compile(
        r"(?:be/(?P<id>\d{4}[\dA-Z]\d{5}|\d{4}-\d\d-\d\d/\d\d)"
        r"|(?:https?://)?(?:www\.)?ejustice\.just\.fgov\.be/(?:eli/[\w-]+/\d{4}/\d\d/\d\d/|cgi_loi/article\.pl\?(?:[^#\s]*&)?numac_search=)(?P<address>\d{4}[\dA-Z]\d{5})(?:/(?:justel|moniteur|staatsblad))?(?:&[^#\s]*)?)(?P<provision>#[\w./:-]+)?", re.I
    )),
    # By its number in the Swiss collection, or by its address when another act has taken the number over.
    _Form("ch", "ch", _ALL, _as("ch"), re.compile(
        r"(?:ch/(?P<id>\d+(?:\.\d+)*|cc/\d+/[\w-]+)"
        r"|(?:https?://)?(?:www\.fedlex|fedlex\.data)\.admin\.ch/eli/(?P<address>cc/\d+/[\w-]+)(?:/\d{8})?(?:/(?:de|fr|it|rm|en))?/?)(?P<provision>#[\w/-]+)?"
    )),
    _Form("at", "at", _ALL, _as("at"), re.compile(r"(?:at/|https?://(?:www\.|ogd\.)?ris\.bka\.gv\.at/GeltendeFassung\.wxe\?(?![^#]*\bAbfrage=Lr)(?:[^&#]*&)*Gesetzesnummer=)(?P<id>\d{8})(?:&[^#]*)?", re.I)),
    _Form("nl", "nl", _ALL, _number, re.compile(r"(?:https?://wetten\.overheid\.nl/)?(?P<id>BWBR\d{7})(?:/\d{4}-\d\d-\d\d(?:/\d+)?)?/?(?:\?[^#\s]*)?(?P<provision>#[\w.:-]+)?")),
    # A title of the United States Code, and a section behind it: us/usc/29/207, 29 U.S.C. 207, or its address on one of two sites.
    *(_Form("us", "us", _ALL, lambda part: f"us/usc/{int(part['title'])}", re.compile(form, re.I)) for form in (
        r"us/usc/(?P<title>\d{1,2})(?P<provision>/\d[\w().–-]*)?",
        r"(?P<title>\d{1,2}) U\.? ?S\.? ?C\.?(?: ?A\.)? ?(?:§+ ?|sections? |sec\. )?(?P<provision>\d[\w().–-]*)",
        r"https?://uscode\.house\.gov/us/usc/t(?P<title>\d{1,2})/s(?P<provision>\d[\w–-]*)/?(?:[?#].*)?",
        r"https?://uscode\.house\.gov/view\.xhtml\?(?:[^#\s]*&)?req=(?:\(?title:|granuleid:USC-(?:prelim|\d{4})-title)(?P<title>\d{1,2})(?:-section|(?: |%20|\+)section:)(?P<provision>\d[\w–-]*)[^\s]*",
        r"https?://(?:www\.)?govinfo\.gov/link/uscode/(?P<title>\d{1,2})/(?P<provision>\d[\w–-]*)/?(?:[?#].*)?",
        r"https?://(?:www\.)?govinfo\.gov/content/pkg/USCODE-\d{4}-title(?P<title>\d{1,2})/html/USCODE-[\w-]*?-sec(?P<provision>\d[\w–-]*)\.html?",
    )),
    # A part of the US Code of Federal Regulations, and a section behind it: us/29/541, 29 CFR 541.600, or an address of ecfr.gov.
    # The letter of a part stays as it was written: there is a part 5b and a part 16A.
    *(_Form("us", "us", _ALL, lambda part: f"us/{part['title']}/{part['part']}", re.compile(form, re.I)) for form in (
        rf"us/(?P<title>\d{{1,2}})/(?P<part>{_CFR_PART}){_CFR_REST}",
        rf"(?P<title>\d{{1,2}}) C\.?F\.?R\.? (?:part |§+ ?)?(?P<part>{_CFR_PART}){_CFR_REST}",
        rf"https?://(?:www\.)?ecfr\.gov/(?:current|on/\d{{4}}-\d\d-\d\d)/title-(?P<title>\d{{1,2}})/(?:[^/?#]+/)*?(?:part|section)-(?P<part>{_CFR_PART}){_CFR_REST}/?(?:[?#].*)?",
    )),
    # An act of the consolidated statutes of Canada, a regulation (SOR, SI, or a chapter of the C.R.C. of 1978), or the address of one.
    *(_Form("ca", "ca", _ALL, _canada, re.compile(form, re.I)) for form in (
        rf"ca/(?:(?P<act>[A-Z]-\d+(?:\.\d+)?)|{_CA_REGULATION})",
        r"(?P<set>SOR|DORS)/(?P<no>\d+-\d+[a-z]?)|C\.R\.C\.,? ?ch?\. ?(?P<chapter>\d+)",
        rf"https?://(?:www\.)?laws(?:-lois)?\.justice\.gc\.ca/(?:eng/(?:acts|regulations)|fra/(?:lois|reglements))/(?:(?P<act>[A-Z]-\d+(?:\.\d+)?)|{_CA_REGULATION})(?P<provision>/(?:section|article)-[\w.]+(?:-\d{{8}})?(?=\.html))?(?:\.html|/[\w-]+\.html|/)?(?:[?#].*)?",
    )),
    # By kind, number and year, or by the key in the address of its page, which acts without a usual number have too.
    _Form("pt", "pt", _ALL, _portugal, re.compile(
        r"pt/(?P<id>(?:lei|lei-organica|decreto-lei|decreto-regulamentar|decreto|portaria)/\d+(?:-[A-Z]+\d*)?/(?:\d{4}|\d\d)|[a-z]+(?:-[a-z]+)*/\d{4}-\d{5,})"
        r"|https?://(?:www\.)?diariodarepublica\.pt/dr/legislacao-consolidada/(?P<address>[a-z]+(?:-[a-z]+)*/\d{4}-\d{5,})(?:-\d+)?/?(?:[?#].*)?"
        rf"|https?://data\.dre\.pt/eli/(?P<eli>(?:{'|'.join(PT_ELI.values())})/\d+(?:-[A-Z]+\d*)?/\d{{4}})(?:/.*)?", re.I
    )),
    # The end of its address after eli/etat/leg/. A code goes by its name.
    _Form("lu", "lu", _ALL, _as("lu"), re.compile(
        r"(?:lu/|(?:https?://)?(?:www\.|data\.)?legilux\.public\.lu/eli/etat/leg/)(?P<id>code/[a-z_]+|[a-z_]+/\d{4}/\d\d/\d\d/[a-z]+\d+)"
        r"(?:/jo|/consolide(?=/\d))?(?:/\d{8})?(?:/fr)?(?:/(?=$|#))?(?P<provision>[#/]art_[\w.-]+)?(?:/\d{8})?"
    )),
    # A Finnish act by year and number, in old years with one more number: fi/2001/55, fi/1889/39-001, or an address of Finlex.
    _Form("fi", "fi", _ALL, _as("fi"), re.compile(
        r"(?:fi/(?P<id>\d{4}/\d+(?:-\d{3})?)"
        r"|https?://(?:www\.)?finlex\.fi/(?:fi/lainsaadanto|sv/lagstiftning|en/legislation)/(?P<address>\d{4}/\d+(?:-\d{3})?)/?(?:\?[^#\s]*)?"
        r"|https?://data\.finlex\.fi/eli/sd/(?P<eli>\d{4}/\d+(?:-\d{3})?)(?:/[\w/-]*)?)(?P<provision>#[\w-]+)?", re.I
    )),
    # The number of any version of an act. The pages in English have numbers of their own and are translations, not the law.
    _Form("ee", "ee", _ALL, _as("ee"), re.compile(
        r"(?:ee/|(?:https?://)?(?:www\.)?riigiteataja\.ee/(?:et/)?akt/)(?P<id>\d{4,12})(?:\.xml)?(?:[?&]leiaKehtiv)?(?P<provision>#para\d+(?:b\d+)?(?:lg[\db]+)?(?:p[\db]+)?)?", re.I
    )),
    # A Czech act by year and number, cz/2012/89, as people cite it, "89/2012 Sb.", or its address. Without a collection it is one of the laws (sb).
    _Form("cz", "cz", _ALL, _as("cz", lambda n: n.lower().removeprefix("sb/")), re.compile(
        r"(?:cz/(?P<id>(?:(?:sb|sm|ul0|ul1)/)?\d{4}/n?\d+)"
        r"|https?://(?:(?:www\.)?e-sbirka\.gov\.cz/(?:eli/cz/)?|opendata\.eselpoint\.gov\.cz/esel-esb/eli/cz/)(?P<address>(?:sb|sm|ul0|ul1)/\d{4}/n?\d+)(?:/\d{4}-\d\d-\d\d)?/?(?:\?[^#\s]*)?)"
        r"(?P<provision>(?:#|/dokument/)[\w/().-]+)?", re.I
    )),
    _Form("cz", "cz", _ALL, lambda part: f"cz/{'sm/' if part.get('treaty') else ''}{part['year']}/{part['no'].lower()}", re.compile(
        r"(?:č\. ?)?(?P<no>n?\d+)/(?P<year>\d{4}) Sb\.(?P<treaty> ?m\. ?s\.)?(?P<provision>(?:#|/dokument/)[\w/().-]+)?", re.I
    )),
    # The number of an act on likumi.lv, which all its versions share, or its address there. The pages in English are translations.
    _Form("lv", "lv", _ALL, _as("lv"), re.compile(
        r"(?:lv/|https?://(?:www\.|m\.)?likumi\.lv/(?:ta/id/|(?:doc|ta)\.php\?(?:[^#\s]*&)?id=))(?P<id>\d{1,8})(?:-[^/?#\s]*)?(?:/redakcijas-datums/\d{4}/\d\d/\d\d)?/?(?:[?&][^#\s]*)?(?P<provision>#[\w.-]+)?", re.I
    )),
    # A Slovak act by year and number, sk/2001/311, as people cite it, "311/2001 Z. z." or before 1993 "40/1964 Zb." (Czech: Sb.), or its address.
    _Form("sk", "sk", _ALL, _as("sk"), re.compile(
        r"(?:sk/(?P<id>\d{4}/\d+)"
        r"|https?://(?:static\.slov-lex\.sk/static|(?:www\.)?slov-lex\.sk/(?:staticky-obsah-fe/)?(?:ezbierky/)?pravne-predpisy)/SK/ZZ/(?P<address>\d{4}/\d+)(?:/(?:\d{8}|vyhlasene_znenie)(?:\.html)?)?/?(?:\?[^#\s]*)?)"
        r"(?P<provision>#[\w.-]+)?", re.I
    )),
    _Form("sk", "sk", _ALL, lambda part: f"sk/{part['year']}/{part['no']}", re.compile(r"(?:č\.\s?)?(?P<no>\d+)/(?P<year>\d{4})\s?(?:Z\.\s?z\.|Zb\.)(?P<provision>#[\w.-]+)?", re.I)),
    # The number that e-Gov gives a law: the year of the era, the kind and the number of the act, always 15 characters.
    _Form("jp", "jp", _ALL, _as("jp", str.upper), re.compile(
        r"(?:jp/|https?://laws\.e-gov\.go\.jp/law/)(?P<id>\d{3}[A-Z][A-Z0-9]{11})(?:/\d{8}_[A-Z0-9]{15})?/?(?:\?[^#\s]*)?(?P<provision>#[\w:-]+)?", re.I
    )),
    # The id of a law on the federal register, which its later versions share, or its address there. au/C2022C00321 is one version.
    _Form("au", "au", _ALL, _as("au", str.upper), re.compile(
        r"(?:au/|https?://(?:www\.)?legislation\.gov\.au/(?:(?:Details|Series|Latest)/)?)(?P<id>[CF]\d{4}[A-Z]\d{5})(?:/[^?#\s]*)?(?:[?#].*)?", re.I
    )),
    # The chapter number of an ordinance (hk/486) or of a law made under one (hk/485N), or its address. "Cap. 486" alone is not
    # enough: Malta and others number their laws by chapter too. An instrument (hk/A101) and an ordinance by year and number
    # (hk/2021/32) are known, so that the module can say why it does not have them.
    _Form("hk", "hk", _ALL, _as("hk", lambda n: n.lower() if "/" in n else n.upper()), re.compile(
        r"(?:hk/(?P<id>\d{4}/(?:ln|er)?\d+|A?\d+[A-Z]*)"
        r"|https?://(?:www\.)?elegislation\.gov\.hk/hk/(?:cap)?(?P<address>\d{4}/(?:ln|er)?\d+|A?\d+[A-Z]*))(?P<provision>/(?:sch|s)\w+)?(?:[!@?#].*)?", re.I
    )),
    # The pcode of a law on the database of the Ministry of Justice of Taiwan, or an address there, which can name one article.
    _Form("tw", "tw", _ALL, _as("tw", str.upper), re.compile(
        r"(?:tw/|https?://law\.moj\.gov\.tw/(?:ENG/)?LawClass/Law\w+\.aspx\?(?:[^#\s]*&)?pcode=)(?P<id>[A-Z]\d{7})(?:&(?!flno=)[^&#\s]*)*(?P<provision>&flno=\d+(?:-\d+)*)?(?:&[^#\s]*)?(?:#\S*)?", re.I
    )),
    # A Korean law by its number on law.go.kr (법령ID), which all its versions share, by the number of one version (법령일련번호), or by its name
    # behind kr/ or in an address. A name alone is no number: every phrase that ends in "법" would look like one.
    _Form("kr", "kr", _ALL, _korea, re.compile(
        r"(?:kr/(?:(?P<id>\d{6})|mst-(?P<version>\d{1,8}))|https?://(?:www\.)?law\.go\.kr/(?:LSW/)?lsInfoP\.do\?(?:[^#\s]*&)?(?:lsId=(?P<address>\d{6})|lsiSeq=(?P<page>\d{1,8}))(?!\d)[^\s]*)", re.I
    )),
    _Form("kr", "kr", _ALL, _korea, re.compile(
        r"(?:kr/(?P<id>[\u1100-\u11ff가-힣][^/?#\n]{1,300})"
        r"|https?://(?:www\.)?law\.go\.kr/(?:법령|%EB%B2%95%EB%A0%B9)/(?P<address>(?!(?:제개정문|신구법비교|3단비교|최신|시행예정)|%EC%A0%9C%EA%B0%9C%EC%A0%95%EB%AC%B8)[^/?#\s]{2,900}))"
        r"(?:/\([\d,]+\))?(?P<provision>/(?:제|%EC%A0%9C)[^/?#\s]+)?/?(?:[?#].*)?", re.I
    )),
    # The number in the address of a law of Georgia (the country) on the site of its Legislative Herald, which all its versions share.
    _Form("ge", "ge", _ALL, _as("ge"), re.compile(
        r"(?:ge/|https?://(?:www\.)?matsne\.gov\.ge/(?:(?:ka|en|ru)/)?document/view/)(?P<id>\d{3,8})/?(?:\?[^#\s]*)?(?P<provision>#[\w!:.-]+)?", re.I
    )),
    # A Danish act or edition by its year and number in Lovtidende A, dk/2017/1002, as the site cites it, "LBK nr 1002 af 24/08/2017", or its address.
    *(_Form("dk", "dk", _ALL, _year_first("dk"), re.compile(form + r"/?(?P<provision>#[\w.-]+)?(?:[?#].*)?", re.I)) for form in (
        r"dk/(?P<year>\d{4})/(?P<no>\d+)",
        r"(?:LBK|LOV) nr\.? (?P<no>\d+) af \d\d/\d\d/(?P<year>\d{4})",
        r"https?://(?:www\.)?retsinformation\.dk/eli/lta/(?P<year>\d{4})/(?P<no>\d+)(?:/(?:dan|xml|html|pdf))*",
    )),
    # The number in the address of an act of Armenia on ARLIS. Each version has a number of its own, and its page names that of the act.
    _Form("am", "am", _ALL, _as("am"), re.compile(r"(?:am/|https?://(?:www\.)?arlis\.am/(?:hy/)?acts/)(?P<id>\d{1,8})(?:/latest)?/?(?:[?#].*)?", re.I)),
    # A Norwegian act or central regulation by its day and number, no/lov/2005-06-17-62, as Lovdata cites it, LOV-2005-06-17-62, or its
    # address. Old acts have no number: no/lov/1814-05-17.
    _Form("no", "no", _ALL, _norway, re.compile(
        r"(?:no/(?P<id>(?:lov|forskrift)/\d{4}-\d\d-\d\d(?:-\d+)?)"
        r"|(?P<cited>(?:LOV|FOR)-\d{4}-\d\d-\d\d(?:-\d+)?)"
        r"|https?://(?:www\.)?lovdata\.no/(?:dokument/(?:NL|SF|LTI)/)?(?P<address>(?:lov|forskrift)/\d{4}-\d\d-\d\d(?:-\d+)?)"
        r"|https?://(?:www\.)?lovdata\.no/eli/(?P<eli>(?:lov|forskrift)/\d{4}/\d\d/\d\d(?:/\d+)?)(?:/nor)?(?:/html)?)"
        r"(?P<provision>/(?:§|%C2%A7)[^/?#\s]+)?(?:/ledd/\d+)?/?(?:[?#].*)?", re.I
    )),
    # A Swedish act by its number in Svensk författningssamling, se/1982:80 or SFS 1982:80, or its address at the parliament.
    _Form("se", "se", _ALL, _as("se", lambda n: n.replace("-", ":")), re.compile(
        r"(?:(?:se/|SFS ?)(?P<id>\d{4}:\d+)"
        r"|https?://data\.riksdagen\.se/dokument/sfs-(?P<address>\d{4}-\d+)(?:\.\w+)?"
        r"|https?://(?:www\.)?riksdagen\.se/sv/dokument-och-lagar/dokument/svensk-forfattningssamling/[^/?#]*_sfs-(?P<eli>\d{4}-\d+))/?(?:[?#].*)?", re.I
    )),
    # A German federal law by the name of its folder on gesetze-im-internet.de, which is mostly its abbreviation, or its address there.
    _Form("de", "de", _ALL, _as("de", str.lower), re.compile(
        r"(?:de/(?P<id>[a-z0-9_][a-z0-9_-]*)"
        r"|https?://(?:www\.)?gesetze-im-internet\.de/(?P<address>[a-z0-9_][a-z0-9_-]*))(?:/(?:(?P<provision>(?:__|art_)\d+[a-z]*)\.html|index\.html|xml\.zip|BJNR\w+\.html|[\w-]+\.pdf)?)?(?:[?#].*)?", re.I
    )),
    # An act of Liechtenstein by year and number in its gazette, li/1921.015, as people cite it, "LGBl. 1921 Nr. 15", or its address. Austrian
    # states write the year last: "LGBl. Nr. 15/1921".
    _Form("li", "li", _ALL, _liechtenstein, re.compile(
        r"(?:li/(?P<id>\d{4}\.\d{1,3})|(?P<cited>LGBl\.? ?\d{4} Nr\.? ?\d{1,3})"
        r"|(?:https?://)?(?:www\.)?gesetze\.li/(?:konso|chrono)/(?:html/|pdf/)?(?P<address>\d{4}(?:\.\d{1,3}|\d{6})))/?(?:[?#].*)?", re.I
    )),
    # A law of Costa Rica by the number of its record in SINALEVI, or its address there. The number of the law itself is not enough: decrees have theirs too.
    _Form("cr", "cr", _ALL, _as("cr"), re.compile(r"(?:cr/|https?://(?:www\.)?sinalevi\.go\.cr/ResultadosNormativa/Informacion\?(?:[^#\s]*&)?param1=)(?P<id>\d{1,7})(?:&[^#\s]*)?(?:#.*)?", re.I)),
    # A law of Chile by the number of its record in Ley Chile (idNorma), or its address there. The number of the law itself is not enough: decrees have theirs too.
    _Form("cl", "cl", _ALL, _as("cl"), re.compile(
        r"(?:cl/|https?://(?:www\.)?(?:bcn\.cl/leychile|leychile\.cl)/(?:(?:consulta/)?navegar\?(?:[^#\s]*&)?idNorma|N\?(?:[^#\s]*&)?i)=)(?P<id>\d{1,9})(?:&[^#\s]*)?(?:#.*)?", re.I
    )),
    # A federal law of Mexico by the name of its page at the Chamber of Deputies, which is mostly its abbreviation, or the address of that page.
    _Form("mx", "mx", _ALL, _as("mx", str.lower), re.compile(r"(?:mx/|https?://(?:www\.)?diputados\.gob\.mx/LeyesBiblio/ref/)(?P<id>[a-z][a-z0-9_]*)(?:\.htm)?(?:[?#].*)?", re.I)),
    # An Irish act by year and number, as its address on both sites has it: ie/2004/act/27 for No. 27 of 2004.
    _Form("ie", "ie", _ALL, _as("ie", str.lower), re.compile(
        r"(?:ie/|(?:https?://)?(?:www\.irishstatutebook|irishstatutebook|revisedacts\.lawreform)\.ie/eli/)(?P<id>\d{4}/act/\d+)(?P<provision>/(?:section|schedule)/\w+)?"
        r"(?:/(?:front|enacted|revised|en|ga|html|print|pdf))*/?(?:[?#].*)?", re.I
    )),
    # A Polish act by its year and position in Dziennik Ustaw, pl/1974/141, as people cite it, "Dz.U. 1974 nr 24 poz. 141", or its address.
    *(_Form("pl", "pl", _ALL, _year_first("pl"), re.compile(form, re.I)) for form in (
        r"pl/(?:DU/)?(?P<year>\d{4})/(?P<no>\d+)",
        r"Dz\. ?U\. ?(?:z )?(?P<year>\d{4})(?: r\.)?,?(?: Nr \d+,?)? poz\. ?(?P<no>\d+)",
        r"https?://isap\.sejm\.gov\.pl/isap\.nsf/DocDetails\.xsp\?id=WDU(?P<year>\d{4})\d{3}(?P<no>\d{4})",
        r"https?://(?:api\.sejm\.gov\.pl/eli/acts|eli\.gov\.pl/eli)/DU/(?P<year>\d{4})/(?P<no>\d+)(?:/[\w./]*)?",
    )),
    # A Turkish act by its kind, series and number, tr/1.5.4857, as the site names its files, or its address there. "4857 sayılı Kanun" is not
    # enough: the numbers began anew with each series (Tertip), so that two laws can have the number 2004.
    _Form("tr", "tr", _ALL, _as("tr"), re.compile(
        r"(?:tr/(?P<id>\d{1,2}\.\d\.\d+)|https?://(?:www\.)?mevzuat\.gov\.tr/MevzuatMetin/(?P<address>\d{1,2}\.\d\.\d+)\.(?:pdf|docx?))(?:#.*)?", re.I
    )),
    _Form("tr", "tr", _ALL, lambda part: f"tr/{part['kind']}.{part['series']}.{part['no']}", re.compile(  # its three fields in any order, each once
        r"https?://(?:www\.)?mevzuat\.gov\.tr/(?:anasayfa/MevzuatFihristDetayIframe|mevzuat)/?\?"
        r"(?=[^#]*MevzuatTur=(?P<kind>\d{1,2})(?!\d))(?=[^#]*MevzuatTertip=(?P<series>\d)(?!\d))(?=[^#]*MevzuatNo=(?P<no>\d+))(?:&?Mevzuat(?:No|Tur|Tertip)=\d+){3}(?:#.*)?", re.I
    )),
    # A French text or article by its identifier on Légifrance, an act by its number, "loi n° 89-462", or an address there. Only acts since 1945
    # have a number with the year before it, which no other country writes in this way. A code goes by its name behind "fr/": others have a Code civil too.
    _Form("fr", "fr", _ALL, _france, re.compile(
        r"(?:fr/)?(?P<id>(?:LEGITEXT|JORFTEXT|LEGIARTI|JORFARTI)\d{12}|(?<=fr/)(?:code|livre)-[a-z0-9-]+)(?P<provision>#LEGIARTI\d{12})?"
        r"|https?://(?:www\.|beta\.)?legifrance\.gouv\.fr/(?:[\w-]+/)*(?:affich\w+\.do\?(?:[^#\s]*?&)??cidTexte=)?(?P<address>(?:LEGITEXT|JORFTEXT|LEGIARTI|JORFARTI)\d{12})(?:[/?&#;]\S*)?", re.I
    )),
    _Form("fr", "fr", _ALL, _france, re.compile(
        r"(?:fr/(?P<kind>loi|loi-organique|loi-constitutionnelle|ordonnance|decret|decret-loi)/(?P<no>\d{2}(?:\d\d)?-\d{1,5}))", re.I
    )),
    _Form("fr", "fr", _ALL, _france, re.compile(
        r"(?P<kind>loi|loi organique|loi constitutionnelle|ordonnance|d[ée]cret|d[ée]cret-loi) (?:n[°ºo.]* ?)?(?P<no>\d{2}(?:\d\d)?[-\u2011]\d{1,5})(?: du \d{1,2}(?:er)? [^\W\d]+ \d{4}(?: .*)?)?", re.I
    )),
    # An act of Monaco by the end of its address: mc/code/code-civil, mc/loi/1963/03-16-729, mc/constitution.
    _Form("mc", "mc", _ALL, _as("mc", str.lower), re.compile(
        r"(?:mc/|https?://(?:www\.)?legimonaco\.mc/(?:tnc/)?)(?P<id>constitution|code/[a-z0-9-]+|(?:loi|ordonnance-loi|ordonnance|arrete-[a-z]+|decision-[a-z]+|autre-texte-reglementaire)/\d{4}/\d\d-\d\d-[\w.-]+?)(?:@\d{4}\.\d\d\.\d\d)?/?(?:[?#].*)?", re.I
    )),
    # An act of Gibraltar by the end of its address, which closes with the number of its page: gi/employment-act-9.
    _Form("gi", "gi", _ALL, _as("gi", str.lower), re.compile(r"(?:gi/|https?://(?:www\.)?gibraltarlaws\.gov\.gi/legislations/)(?P<id>[a-z0-9-]*[a-z][a-z0-9-]*-\d+)(?:/version/\d\d-\d\d-\d{4})?/?(?:[?#].*)?", re.I)),
    # A chapter or subsidiary legislation of Malta. "Cap. 486" alone also names a law of Hong Kong, so the words "Laws of Malta" must stand there.
    _Form("mt", "mt", _ALL, _as("mt", str.lower), re.compile(
        r"(?:mt/|https?://(?:www\.)?legislation\.mt/eli/)(?P<id>cap/\d+[a-z]?|sl/[\da-z]+\.\d+|const)(?:/\d{8})?(?:/(?:eng|mlt))?(?:/[a-z]+)?/?(?:[?#].*)?", re.I
    )),
    _Form("mt", "mt", _ALL, lambda part: f"mt/cap/{part['no'].lower()}", re.compile(r"(?:cap\.? *|chapter +)(?P<no>\d+[a-z]?),? *(?:of +the +)?laws +of +malta", re.I)),
    # The forms of other countries stand before this one, which would take any "xx/2001/55" for a UK act.
    _Form("uk", "uk", _ALL, _number, re.compile(
        rf"(?:https?://(?:www\.)?legislation\.gov\.uk/)?(?:id/)?(?P<id>{_UK})(?P<provision>(?:/[\w.-]+)*?)"
        r"(?:/(?:\d{4}-\d\d-\d\d|enacted|made|adopted|contents|data\.\w+))*/?"
    )),
)


@dataclass(frozen=True)
class Act:
    jurisdiction: str
    source: str  # the subcommand: `fazan law boe`
    commands: tuple[str, ...]
    id: str
    provision: str = ""  # what an address names inside the act: "/section/21"


def recognise(text: str) -> Act | None:
    """The act that a number, or an address on the site of its source, names. None: no form known here."""
    if state := named_in_a_state(text):
        code, act, section = state
        return Act(code, code, _ALL, f"{code}/{act}", f"/{section}" if section else "")
    if region := named_in_a_region(text):
        code, number, provision = region
        return Act(code, code, _ALL, number, provision)
    for form in _FORMS:
        if found := form.pattern.fullmatch(text.strip()):
            part = {name: value for name, value in found.groupdict().items() if value}
            number, provision = form.written(part), part.get("provision", "")
            return Act(form.jurisdiction, form.source, form.commands, number, "/" + provision.lstrip("/") if provision and number.startswith("us/usc/") else provision)
    return None


def numbers(number: str) -> set[str]:
    """Every number an act goes by: 02019L0771-20220101 is a consolidated text of 32019L0771."""
    consolidated = re.fullmatch(r"0(\d{4}[A-Z].*?)(?:-\d{8})?", number)
    return {"0" + consolidated[1], "3" + consolidated[1]} if consolidated else {number}


def corrected(celex: str) -> str:
    """The act that an EU corrigendum corrects: 32019L0771 for 32019L0771R(01)."""
    return re.sub(r"R\(\d+\)$", "", celex)
