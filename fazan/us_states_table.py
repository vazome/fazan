"""The US states whose statutes `fazan law us-tx` and the like read: one row for each. It imports nothing of Fazan, since `act`
knows the numbers of laws by it. The next state of a kind known in `us_states` needs a row here and a line in its `READERS`."""
from __future__ import annotations

from dataclasses import dataclass, field
import re


@dataclass(frozen=True)
class State:
    code: str  # us-tx: the state's two letters with us- in front, which no other number has
    name: str
    way: str  # how the wording of a day is proved: by_date, editions, notes or archives, told in `us_states`
    first: str  # the first day the source can speak of
    act: str  # form of a code, title or chapter, the part of the number after us-tx/
    section: str  # form of the number of a section
    cite: str  # how people cite one: {act} and {section}, {name} of the code
    example: str  # a law, as `fazan compare` takes it
    article: str  # and one of its sections
    hosts: tuple[str, ...]  # where its official texts come from, each with a dot before it
    credit: str  # what the publisher asks for, or says of its text: docs/source-terms.md
    pace: float  # seconds between two requests to one host
    cited: tuple[str, ...] = ()  # the usual citations, as regular expressions with (?P<section>) and (?P<act>) or (?P<name>)
    codes: dict[str, tuple[str, ...]] = field(default_factory=dict)  # code -> its name, then the short forms in citations
    act_of_section: str = ""  # when the section alone tells its act: the form of that part, as chapter 83 in 83.57
    capital_titles: bool = False  # 28:2A-101, 27A: the letter of a title is a capital, though people write it small
    capital_parts: bool = False  # 17C-5A-1a: only the letters behind the last number are small
    prefix: str = ""  # of a code of regulations, in front of the number of its title or agency; a citation leaves it out
    language: str = "English"  # of the words that `fazan search --in` looks through


_SECTION_SIGN = r"(?:§+|[Ss]ections?|[Ss]ecs?\.|[Ss]s?\.)\s*"
_TX_CODES = {
    "AG": ("Agriculture Code", "Agric."), "AL": ("Alcoholic Beverage Code", "Alco. Bev."), "BC": ("Business & Commerce Code", "Bus. & Com."), "BO": ("Business Organizations Code", "Bus. Orgs."),
    "CP": ("Civil Practice and Remedies Code", "Civ. Prac. & Rem."), "CR": ("Code of Criminal Procedure", "Crim. Proc."), "ED": ("Education Code", "Educ."), "EL": ("Election Code", "Elec."),
    "ES": ("Estates Code", "Est."), "FA": ("Family Code", "Fam."), "FI": ("Finance Code", "Fin."), "GV": ("Government Code", "Gov't"), "HS": ("Health and Safety Code", "Health & Safety"),
    "HR": ("Human Resources Code", "Hum. Res."), "IN": ("Insurance Code", "Ins."), "LA": ("Labor Code", "Lab."), "LG": ("Local Government Code", "Loc. Gov't"), "NR": ("Natural Resources Code", "Nat. Res."),
    "OC": ("Occupations Code", "Occ."), "PW": ("Parks and Wildlife Code", "Parks & Wild."), "PE": ("Penal Code", "Penal"), "PR": ("Property Code", "Prop."),
    "SD": ("Special District Local Laws Code", "Spec. Dists."), "TX": ("Tax Code", "Tax"), "TN": ("Transportation Code", "Transp."), "UT": ("Utilities Code", "Util."), "WA": ("Water Code", "Water"),
}

_CA_CODES = {
    "BPC": ("Business and Professions Code", "Bus. & Prof."), "CCP": ("Code of Civil Procedure", "Civ. Proc."), "CIV": ("Civil Code", "Civ."), "COM": ("Commercial Code", "Com."), "CORP": ("Corporations Code", "Corp."),
    "EDC": ("Education Code", "Educ.", "Ed."), "ELEC": ("Elections Code", "Elec."), "EVID": ("Evidence Code", "Evid."), "FAM": ("Family Code", "Fam."), "FIN": ("Financial Code", "Fin."), "FGC": ("Fish and Game Code", "Fish & Game"),
    "FAC": ("Food and Agricultural Code", "Food & Agric.", "Food & Agr."), "GOV": ("Government Code", "Gov't", "Gov."), "HNC": ("Harbors and Navigation Code", "Harb. & Nav."), "HSC": ("Health and Safety Code", "Health & Saf."),
    "INS": ("Insurance Code", "Ins."), "LAB": ("Labor Code", "Lab."), "MVC": ("Military and Veterans Code", "Mil. & Vet."), "PEN": ("Penal Code", "Pen."), "PROB": ("Probate Code", "Prob."), "PCC": ("Public Contract Code", "Pub. Cont."),
    "PRC": ("Public Resources Code", "Pub. Res."), "PUC": ("Public Utilities Code", "Pub. Util."), "RTC": ("Revenue and Taxation Code", "Rev. & Tax."), "SHC": ("Streets and Highways Code", "Sts. & High."),
    "UIC": ("Unemployment Insurance Code", "Unemp. Ins."), "VEH": ("Vehicle Code", "Veh."), "WAT": ("Water Code", "Wat."), "WIC": ("Welfare and Institutions Code", "Welf. & Inst."),
}

_MD_CODES = {
    "GAG": ("Agriculture", "Agric."), "GAB": ("Alcoholic Beverages and Cannabis", "Al. Bev. & Cannabis"), "GBO": ("Business Occupations and Professions", "Bus. Occ. & Prof."), "GBR": ("Business Regulation", "Bus. Reg."),
    "GCL": ("Commercial Law", "Com. Law"), "GCA": ("Corporations and Associations", "Corps. & Ass'ns"), "GCS": ("Correctional Services", "Corr. Servs."), "GCJ": ("Courts and Judicial Proceedings", "Cts. & Jud. Proc."),
    "GCR": ("Criminal Law", "Crim. Law"), "GCP": ("Criminal Procedure", "Crim. Proc."), "GEC": ("Economic Development", "Econ. Dev."), "GED": ("Education", "Educ."),
    "GEL": ("Election Law", "Elec. Law"), "GEN": ("Environment", "Env't"), "GET": ("Estates and Trusts", "Est. & Trusts"), "GFL": ("Family Law", "Fam. Law"),
    "GFI": ("Financial Institutions", "Fin. Inst."), "GGP": ("General Provisions", "Gen. Prov."), "GHG": ("Health - General", "Health-Gen."), "GHO": ("Health Occupations", "Health Occ."),
    "GHS": ("Housing and Community Development", "Hous. & Cmty. Dev."), "GHU": ("Human Services", "Hum. Servs."), "GIN": ("Insurance", "Ins."), "GLE": ("Labor and Employment", "Lab. & Empl."),
    "GLU": ("Land Use", "Land Use"), "GLG": ("Local Government", "Local Gov't"), "GNR": ("Natural Resources", "Nat. Res."), "GPS": ("Public Safety", "Pub. Safety"),
    "GPU": ("Public Utilities", "Pub. Util."), "GRP": ("Real Property", "Real Prop."), "GSF": ("State Finance and Procurement", "State Fin. & Proc."), "GSG": ("State Government", "State Gov't"),
    "GSP": ("State Personnel and Pensions", "State Pers. & Pens."), "GTG": ("Tax - General", "Tax-Gen."), "GTP": ("Tax - Property", "Tax-Prop."), "GTR": ("Transportation", "Transp."),
}

_LA_CODES = {
    "RS": ("Revised Statutes", "R.S.", "Rev. Stat."), "CC": ("Civil Code", "Civ.", "C.C."), "CCP": ("Code of Civil Procedure", "Civ. Proc.", "C.C.P."), "CCRP": ("Code of Criminal Procedure", "Crim. Proc.", "C.Cr.P."),
    "CE": ("Code of Evidence", "Evid.", "C.E."), "CHC": ("Children's Code", "Child.", "Ch.C."),
}

STATES = {
    s.code: s
    for s in (
        State(
            "us-tx", "Texas", "by_date", "20040101", r"[A-Z]{2}", r"\d+[A-Z]*\.\d+[A-Z]*", "Texas {name} § {section}", "us-tx/PR", "92.019", (".tcss.legis.texas.gov", ".statutes.capitol.texas.gov", ".capitol.texas.gov"),
            "Texas Constitution and Statutes, Texas Legislative Council (https://statutes.capitol.texas.gov). The site does not call its text official.", 1.0,
            (
                rf"Tex(?:as|\.)?,? (?P<name>[A-Z][\w.,&' ]+?) Code(?: Ann\.)?,? {_SECTION_SIGN}(?P<section>[^\s(]+)",
                r"Tex(?:as|\.)?,? Code (?:of )?(?P<name>Crim(?:inal|\.) Proc(?:edure|\.))(?: Ann\.)?,? [Aa]rt(?:icle|\.)\s*(?P<section>[^\s(]+)",
            ),
            _TX_CODES,
        ),
        State(
            "us-fl", "Florida", "editions", "19980101", r"\d{1,4}", r"\d{1,4}\.\d+", "Florida Statutes § {section}", "us-fl/83", "83.57", (".flsenate.gov", ".laws.flrules.org"),
            "Florida Statutes, as shown by the Florida Senate (https://www.flsenate.gov/Laws/Statutes), which calls the information on its site unverified. The acts themselves are the best evidence of the law.", 1.0,
            (
                r"Fla(?:\.|orida) Stat(?:s?\.|utes?)(?: Ann\.)?(?: \(\d{4}\))?,? (?:§+|[Ss]ections?|[Ss]s?\.)\s*(?P<section>[^\s(,]+)",
                r"(?:§+|[Ss]ection|[Ss]\.)\s*(?P<section>[^\s(,]+)(?:\([\w.-]+\))*,? (?:Fla\. Stat\.|Florida Statutes|F\.S\.)",
            ),
            act_of_section=r"\d+",
        ),
        State(
            "us-pa", "Pennsylvania", "notes", "", r"\d{1,2}", r"\d+[A-Z]?\d\d(?:\.\d+)?", "{act} Pa.C.S. § {section}", "us-pa/68", "5105", (".palegis.us",),
            "Pennsylvania Consolidated Statutes, Legislative Data Processing Center (https://www.palegis.us/statutes/consolidated). The site says that it is not intended to replace official versions.", 5.0,
            (r"(?P<act>\d{1,2}) Pa\. ?(?:C\. ?S\.|Cons\. Stat\.)(?: Ann\.)?(?:A\.)? (?:§+|[Ss]ection|[Ss]ec\.) ?(?P<section>[^\s(]+)",),
        ),
        State(
            "us-ca", "California", "archives", "", r"[A-Z]{3,4}", r"\d+(?:\.\d+)*[a-z]*", "California {name} § {section}", "us-ca/CIV", "1950.5", (".downloads.leginfo.legislature.ca.gov", ".leginfo.legislature.ca.gov"),
            "California Legislative Information, Legislative Counsel of California (https://downloads.leginfo.legislature.ca.gov): in the public domain by Government Code § 10248.5.", 1.0,
            (
                rf"Cal(?:ifornia|\.)?,? (?P<name>[A-Z][\w.,&' ]+?) Code(?: Ann\.)?,? {_SECTION_SIGN}(?P<section>[^\s(]+)",
                rf"Cal(?:ifornia|\.)?,? Code (?:of )?(?P<name>Civ(?:il|\.) Proc(?:edure|\.))(?: Ann\.)?,? {_SECTION_SIGN}(?P<section>[^\s(]+)",
            ),
            _CA_CODES,
        ),
        State(
            "us-mo", "Missouri", "by_date", "19400101", r"\d{1,3}", r"\d{1,3}\.\d+(?:[A-Z]?-\d+)?", "RSMo § {section}", "us-mo/290", "290.502", (".revisor.mo.gov",),
            "Revised Statutes of Missouri, Missouri Revisor of Statutes (https://revisor.mo.gov), ©Missouri Legislature. The Revisor calls the text on the site uncertified and unofficial.", 3.0,
            (
                rf"(?:Mo\. (?:Rev\. Stat\.|Ann\. Stat\.|Stat\. Ann\.)|(?:Missouri )?RSMo\.?|Missouri Revised Statutes|Revised Statutes of Missouri),? {_SECTION_SIGN}(?P<section>[^\s(,]+)(?:\([\w.-]+\))*(?: \(\d{{4}}\))?",
                rf"{_SECTION_SIGN}(?P<section>[^\s(,]+)(?:\([\w.-]+\))*,? (?:RSMo\.?|Mo\. Rev\. Stat\.)(?: \d{{4}})?",
            ),
            act_of_section=r"\d+",
        ),
        State(
            "us-ut", "Utah", "by_date", "20140101", r"\d{1,2}[A-Z]?", r"\d{1,2}[A-Z]?-\d+[a-z]?-\d+(?:\.\d+)?", "Utah Code § {section}", "us-ut/41", "41-6a-502", (".le.utah.gov",),
            "Utah Code, Utah State Legislature (https://le.utah.gov), given as it is and without warranty. Free for personal use; name the source in anything commercial.", 10.0,
            (rf"Utah Code(?: Ann(?:\.|otated))?,? {_SECTION_SIGN}(?P<section>[^\s(,]+)(?:\([\w.-]+\))*(?: \(\d{{4}}\))?",),
            act_of_section=r"\d+[A-Z]?",
        ),
        State(
            "us-ia", "Iowa", "editions", "20110101", r"\d+[A-Z]{0,2}", r"\d+[A-Z]{0,2}\.\d+[A-Z]*", "Iowa Code § {section}", "us-ia/92", "92.7", (".legis.iowa.gov",),
            "Iowa Code and Iowa Administrative Code, Legislative Services Agency (https://www.legis.iowa.gov/law). The site calls its files of single sections of the Iowa Code unofficial.", 2.0,
            (rf"(?:Iowa|IA) Code(?: Ann\.)?(?: \(\d{{4}}\))?,? {_SECTION_SIGN}(?P<section>[^\s(,]+)",),
            act_of_section=r"\d+[A-Z]{0,2}",
        ),
        State(
            "us-in", "Indiana", "editions", "20170701", r"\d+(?:\.\d+)?", r"\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?){3}", "Indiana Code § {section}", "us-in/22", "22-2-2-4", (".iga.in.gov",),
            "Indiana Code, Indiana General Assembly (https://iga.in.gov/laws).", 2.0,
            (r"(?:Ind(?:iana|\.) Code(?: Ann\.)?|I\.? ?C\.?)(?: \(\d{4}\))?,? (?:(?:§+|[Ss]ections?|[Ss]ecs?\.|[Ss]\.)\s*)?(?P<section>[^\s(,]+)",),
            act_of_section=r"\d+(?:\.\d+)?",
        ),
        State(
            "us-ct", "Connecticut", "editions", "20190101", r"\d{1,2}[a-z]?", r"\d{1,2}[a-z]?-\d+[a-z]*(?:-\d+[a-z]*)?", "Connecticut General Statutes § {section}", "us-ct/31", "31-58", (".cga.ct.gov", ".search.cga.state.ct.us"),
            "General Statutes of Connecticut, Legislative Commissioners' Office (https://www.cga.ct.gov/current/pub/titles.htm).", 2.0,
            (r"(?:Conn(?:ecticut|\.) Gen(?:eral|\.) Stat(?:utes?|s?\.)(?: Ann\.)?|C\.?G\.?S\.?(?:A\.?)?)(?: \((?:Rev\. to )?\d{4}\))?,? (?:§+|[Ss]ections?|[Ss]ecs?\.|[Ss]\.)\s*(?P<section>[^\s(,]+)",),
            act_of_section=r"\d{1,2}[a-z]?",
        ),
        State(
            "us-dc", "District of Columbia", "archives", "20211018", r"\d{1,2}[a-z]?", r"\d{1,2}[a-z]?(?::\d{1,2}[a-z]?)?[-–]\d+[a-z]?(?:\.\d+)*[a-z]*(?:-\d+)?", "D.C. Code § {section}", "us-dc/32", "32-1003", (".code.dccouncil.gov",),
            "Code of the District of Columbia, Council of the District of Columbia (https://github.com/DCCouncil/law-xml-codified): in the public domain.", 2.0,
            (
                rf"(?:D\. ?C\.|DC|District of Columbia) (?:Official )?Code(?: Ann\.)?(?: \(?\d{{4}}\)?)?,? {_SECTION_SIGN}(?P<section>[^\s(]+)",
                rf"{_SECTION_SIGN}(?P<section>[^\s(]+)(?:\([\w.-]+\))*,? (?:of the )?(?:D\. ?C\.|DC|District of Columbia) (?:Official )?Code",
            ),
            act_of_section=r"\d+[A-Za-z]?",
            capital_titles=True,
        ),
        State(
            "us-mn", "Minnesota", "editions", "20090101", r"\d{1,3}[A-Z]?", r"\d{1,3}[A-Z]?\.\d+[A-Z]*(?:-\d+[A-Z]*)?", "Minnesota Statutes § {section}", "us-mn/504B", "504B.178", (".revisor.mn.gov",),
            "Minnesota Statutes, Office of the Revisor of Statutes (https://www.revisor.mn.gov/statutes/): the official publication of the state. The revisor claims no copyright.", 3.0,
            (
                r"Minn(?:\.|esota) Stat(?:s?\.|utes?)(?: Ann\.)?(?:,? \(?\d{4}\)?)?,? (?:§+|[Ss]ections?|[Ss]ecs?\.) ?(?P<section>[^\s(,]+)(?:\([\w.-]+\))*(?: \(\d{4}\))?(?:,? (?:subd(?:ivision|\.)|para(?:graph|\.)|cl(?:ause|\.)) ?[\w.()-]*\w\)?)*",
            ),
            act_of_section=r"\d+[A-Za-z]?",
        ),
        State(
            "us-va", "Virginia", "notes", "", r"\d{1,2}(?:\.\d+)?[A-Z]?", r"\d{1,2}(?:\.\d+)?[A-Z]?-\d+(?:\.\d+)*(?::\d+(?:\.\d+)*)?", "Virginia Code § {section}", "us-va/55.1", "55.1-1204", (".law.lis.virginia.gov", ".legacylis.virginia.gov"),
            "Code of Virginia, © Commonwealth of Virginia, Virginia Code Commission and Division of Legislative Automated Systems (https://law.lis.virginia.gov/vacode/).", 10.0,
            (
                rf"(?:Va\.|Virginia) Code(?: Ann\.)?,? {_SECTION_SIGN}(?P<section>[^\s(,]+)",
                rf"Code of Virginia,? {_SECTION_SIGN}(?P<section>[^\s(,]+)",
                rf"{_SECTION_SIGN}(?P<section>[^\s(,]+)(?:\([\w.-]+\))*,? of the Code of Virginia",
            ),
            act_of_section=r"[^-]+",
        ),
        State(
            "us-md", "Maryland", "editions", "20190101", r"G[A-Z]{2}", r"\d+(?:\.\d+)?[A-Z]?-(?:\d+[A-Z]?-)?\d+(?:\.\d+)?", "Maryland Code, {name} § {section}", "us-md/GRP", "8-203", (".mgaleg.maryland.gov",),
            "Code of Maryland, as compiled by the Department of Legislative Services (https://mgaleg.maryland.gov). The Laws of Maryland (session laws) are the official laws and prevail over it.", 2.0,
            (rf"(?:Md\.|Maryland),? Code(?: Ann\.)?,? (?P<name>[A-Z][\w.,&' -]+?)(?: Article)?,? {_SECTION_SIGN}(?P<section>[^\s(,]+)",),
            _MD_CODES,
        ),
        State(
            "us-la", "Louisiana", "notes", "", r"RS|CC|CCP|CCRP|CE|CHC", r"(?:\d{1,2}:)?\d+[A-Z]?(?:[.-]\d+)*[A-Z]?", "Louisiana {name} {section}", "us-la/RS", "14:19", (".legis.la.gov",),
            "Louisiana Laws, Louisiana State Legislature (https://legis.la.gov). The site says that its texts are not official or authoritative.", 2.0,
            (
                rf"(?:La\.|Louisiana) (?P<name>R\. ?S\.|Rev\. Stat\.|Revised Statutes)(?: Ann\.)?,? (?:{_SECTION_SIGN})?(?P<section>[^\s(,]+)",
                r"(?:La\.|Louisiana) (?P<name>[A-Z][\w.' ]+?)(?: Ann\.)?,? [Aa]rt(?:icle|\.) ?(?P<section>[^\s(,]+)",
            ),
            _LA_CODES,
        ),
        State(
            "us-sc", "South Carolina", "notes", "", r"\d{1,2}", r"\d{1,2}-\d+[A-Z]?-\d+(?:\.\d+)?", "South Carolina Code § {section}", "us-sc/41", "41-10-30", (".scstatehouse.gov",),
            "South Carolina Code of Laws, unannotated, South Carolina Legislative Council (https://www.scstatehouse.gov/code/statmast.php). This version is not official: the printed code is.", 2.0,
            (
                rf"(?:S\. ?C\.|South Carolina) Code(?: of Laws)?(?: Ann\.)?,? {_SECTION_SIGN}(?P<section>[^\s(,]+)",
                rf"{_SECTION_SIGN}(?P<section>[^\s(,]+)(?:\([\w.-]+\))*,? of the (?:S\. ?C\.|South Carolina) Code(?: of Laws)?",
            ),
            act_of_section=r"\d+",
        ),
        State(
            "us-de", "Delaware", "notes", "", r"\d{1,2}", r"\d{3,5}[A-Z]?", "{act} Del. C. § {section}", "us-de/25", "5514", (".delcode.delaware.gov", ".legis.delaware.gov"),
            "Delaware Code Online, Delaware Code Revisors and Division of Legislative Services (https://delcode.delaware.gov): considered an official version of the code by its publisher.", 2.0,
            (
                rf"(?P<act>\d{{1,2}}) Del\. ?C(?:\.|ode)(?: Ann\.)?,? {_SECTION_SIGN}(?P<section>[^\s(,]+)",
                rf"Del(?:\.|aware) Code(?: Ann\.)?,? (?:tit\.|[Tt]itle) (?P<act>\d{{1,2}}),? {_SECTION_SIGN}(?P<section>[^\s(,]+)",
            ),
        ),
        State(
            "us-ks", "Kansas", "notes", "", r"\d{1,2}[a-z]?", r"\d{1,2}[a-z]?-\d+[a-z]{0,2}\d*[a-z]*(?:[,-]\d+[a-z]*)?", "K.S.A. {section}", "us-ks/58", "58-2550", (".ksrevisor.gov",),
            "Kansas Statutes, Office of Revisor of Statutes (https://ksrevisor.gov/ksa.html). The version on the site is not official: the printed Kansas Statutes Annotated are.", 2.0,
            (
                rf"K\. ?S\. ?A\.(?: \d{{4}} Supp\.)?,? (?:{_SECTION_SIGN})?(?P<section>[^\s(]+)",
                rf"(?:Kan\.|Kansas) Stat(?:\.|utes)(?: Ann(?:\.|otated))?,? {_SECTION_SIGN}(?P<section>[^\s(]+)",
            ),
            act_of_section=r"\d+[a-z]?",
        ),
        State(
            "us-sd", "South Dakota", "notes", "", r"\d{1,2}[A-Z]?", r"\d{1,2}[A-Z]?-\d{1,3}[A-Z]?-\d+[A-Z]?(?:\.\d+)?[A-Z]?", "SDCL {section}", "us-sd/43", "43-32-24", (".sdlegislature.gov",),
            "South Dakota Codified Laws, Legislative Research Council (https://sdlegislature.gov/Statutes). If the site differs from the printed Code, the printed Code prevails.", 2.0,
            (
                rf"S\.?D\.?C\.?L\.?,? (?:{_SECTION_SIGN})?(?P<section>[^\s(,]+)",
                rf"(?:S\. ?D\.|South Dakota) Codified Laws(?: Ann\.)?,? {_SECTION_SIGN}(?P<section>[^\s(,]+)",
            ),
            act_of_section=r"\d+[A-Z]?",
        ),
        State(
            "us-wv", "West Virginia", "notes", "", r"\d{1,2}[A-Z]?", r"\d{1,2}[A-Z]?-\d+[A-Z]{0,2}-\d+[a-z]*", "West Virginia Code § {section}", "us-wv/21", "21-5C-2", (".code.wvlegislature.gov", ".wvlegislature.gov"),
            "West Virginia Code, West Virginia Legislature (https://code.wvlegislature.gov), without warranty for its accuracy.", 2.0,
            (
                rf"(?:W\. ?Va\.|West Virginia) Code(?: Ann\.)?,? {_SECTION_SIGN}(?P<section>[^\s(,]+)",
                rf"{_SECTION_SIGN}(?P<section>[^\s(,]+)(?:\([\w.-]+\))*,? of the (?:W\. ?Va\.|West Virginia) Code",
            ),
            act_of_section=r"\d{1,2}[A-Z]?",
            capital_parts=True,
        ),
        State(
            "us-ok", "Oklahoma", "notes", "", r"\d{1,2}[A-Z]?", r"\d+[A-Z]*(?:[-.:]\d+[A-Z]*)*", "{act} O.S. § {section}", "us-ok/41", "115", (".oklegislature.gov",),
            "Oklahoma Statutes, Oklahoma Legislature (https://www.oklegislature.gov/osStatuesTitle.aspx).", 2.0,
            (
                rf"(?P<act>\d{{1,2}}[A-Z]?) O\. ?S\.(?: ?(?:Supp\. )?\d{{4}})?,? {_SECTION_SIGN}(?P<section>[^\s(,]+)",
                rf"Okla(?:\.|homa) Stat(?:\.|utes)(?: Ann\.)?,? (?:tit\.|[Tt]itle) (?P<act>\d{{1,2}}[A-Z]?),? {_SECTION_SIGN}(?P<section>[^\s(,]+)",
            ),
        ),
        State(
            "us-me", "Maine", "notes", "", r"\d{1,2}(?:-[A-C])?", r"\d+(?:-\d+)?(?:-[A-Z]{1,4})?", "{act} M.R.S. § {section}", "us-me/26", "664", (".legislature.maine.gov",),
            "Maine Revised Statutes, Office of the Revisor of Statutes (https://legislature.maine.gov/statutes/). All copyrights and other rights to statutory text are reserved by the State of Maine. The text on the site is not certified by the Secretary of State.", 2.0,
            (
                rf"(?P<act>\d{{1,2}}(?:-[A-C])?) M\. ?R\. ?S\.(?: ?A\.)?,? {_SECTION_SIGN}(?P<section>[^\s(,]+)",
                rf"(?P<act>\d{{1,2}}(?:-[A-C])?) MRSA?,? {_SECTION_SIGN}(?P<section>[^\s(,]+)",
                rf"Me\. (?:Rev\. )?Stat\.(?: Ann\.)?,? tit\. (?P<act>\d{{1,2}}(?:-[A-C])?),? {_SECTION_SIGN}(?P<section>[^\s(,]+)",
            ),
        ),
        State(
            "us-mt", "Montana", "editions", "20110101", r"\d{1,2}", r"\d{1,2}-\d{1,2}-\d{3,4}", "Montana Code § {section}", "us-mt/39", "39-3-409", (".legmt.gov",),
            "Montana Code Annotated, Montana Legislative Services Division (https://mca.legmt.gov). If it differs from the printed version, the printed version prevails.", 2.0,
            (
                rf"(?:Mont\. Code(?: Ann(?:\.|otated))?|Montana Code(?: Ann(?:\.|otated))?|MCA|M\.C\.A\.),? (?:{_SECTION_SIGN})?(?P<section>[^\s(,]+)",
                rf"(?:{_SECTION_SIGN})?(?P<section>[^\s(,]+)(?:\([\w.-]+\))*,? (?:MCA|M\.C\.A\.)",
            ),
            act_of_section=r"\d+",
        ),
        State(
            "us-vt", "Vermont", "notes", "", r"\d{1,2}[A-C]?", r"\d{1,5}[a-z]{0,3}", "{act} V.S.A. § {section}", "us-vt/21", "384", (".legislature.vermont.gov",),
            "Vermont Statutes Online, Vermont General Assembly (https://legislature.vermont.gov/statutes/). It is an unofficial copy of the Vermont Statutes Annotated that is provided as a convenience.", 30.0,
            (
                rf"(?P<act>\d{{1,2}}[A-C]?) V\. ?S\. ?A\.,? {_SECTION_SIGN}(?P<section>[^\s(,]+)",
                rf"(?P<act>\d{{1,2}}[A-C]?) VSA,? {_SECTION_SIGN}(?P<section>[^\s(,]+)",
                rf"Vt\. Stat\.(?: Ann\.)?,? tit\. (?P<act>\d{{1,2}}[A-C]?),? {_SECTION_SIGN}(?P<section>[^\s(,]+)",
            ),
        ),
    )
}

# The regulations of a state, beside its statutes under the same code. Their numbers begin with letters that no code of statutes has.
REGULATIONS = {
    s.code: s
    for s in (
        State(
            "us-ia", "Iowa", "history", "20080702", r"iac-\d{1,3}", r"\d{1,4}\.\d{1,3}", "Iowa Admin. Code r. {act}", "us-ia/iac-875", "4.2", STATES["us-ia"].hosts, STATES["us-ia"].credit, 2.0,
            (r"(?:Iowa|IA) Admin(?:\.|istrative) Code,? (?:(?:[Rr]ules?|[Rr]\.|§)\s*)?(?P<act>\d{1,3})\s?[—–-]\s?(?P<section>\d+\.\d+)(?:\([\w., -]+\))?",),
            prefix="iac-",
        ),
    )
}


def _bare(words: str) -> str:
    """"Prop.", "Gov't" and "Health & Safety" without signs and small words, to find a code by its name."""
    return re.sub(r"[^a-z]", "", re.sub(r"\b(?:and|of|code)\b", "", words.lower()))


def named(text: str) -> tuple[str, str, str] | None:
    """(state, act, section or "") that a number such as us-tx/PR/92.019, or a usual citation, names. A paragraph behind it, (a)(2), is left out."""
    text = " ".join(text.split())
    for s in (*STATES.values(), *REGULATIONS.values()):
        section = rf"(?P<section>{s.section})(?:\([\w.-]+\))*"
        forms = [rf"{s.code}/(?P<act>{s.act})(?:/{section})?", *([rf"{s.code}/{section}"] if s.act_of_section else [])]
        for form in forms:
            if found := re.fullmatch(form, text, re.I):
                held = found.groupdict()
                return s.code, *_whole(s, held.get("act") or "", held["section"] or "")
        for form in s.cited:
            found = re.fullmatch(form + r"(?:\([\w.-]+\))*", text)
            if not found or not re.fullmatch(s.section, found["section"], re.I):
                continue
            held = found.groupdict()
            act = held.get("act") or next((code for code, names in s.codes.items() if _bare(held.get("name") or "") in map(_bare, names)), "")
            if act or s.act_of_section:
                return s.code, *_whole(s, s.prefix + act, found["section"])
    return None


def _whole(s: State, act: str, section: str) -> tuple[str, str]:
    section = written(s, section)
    act = act or re.match(s.act_of_section, section)[0]
    return act.upper() if not s.prefix and ("[a-z]" not in s.act or s.capital_titles) else act.lower(), section


def written(s: State, section: str) -> str:
    """The number of a section with its letters as the state writes them: 42A.053 in Texas, 273a in California, 63G-6a-102 in Utah,
    47a-1 in Connecticut, 28:2A-101 and 32-1003a in the District of Columbia, whose site writes a long dash."""
    if s.capital_parts:
        parts, dash, last = section.rpartition("-")
        return parts.upper() + dash + last.lower()
    if "[A-Z]" in s.section and "[a-z]" in s.section:  # capitals in the title, small letters behind it
        title, dash, rest = section.partition("-")
        return title.upper() + dash + rest.lower()
    if "[A-Z]" in s.section:
        return section.upper()
    section = section.lower().replace("–", "-")
    return re.sub(r"^\d+[a-z]?(?::\d+[a-z]?)?(?=-)", lambda m: m[0].upper(), section) if s.capital_titles else section
