"""Checks for answer text: most warn for a reader to settle, while direct deadline contradictions block."""
from __future__ import annotations

from datetime import date, timedelta
import re
from typing import Any, Iterable, NamedTuple

from fazan import japanese, passages, us_reports
from fazan._law import DAY, MONTHS, _iso_date, dates_in
from fazan.deadline import REGIMES
from fazan.paragraphs import numbering
from fazan.quotes import LINK, around, cut, cut_words, flat, without_quotations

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
_PARTY = re.compile(rf"^\W*{_NUMBER}(?:antecedentes|alegaciones|(?:the )?(?:applicants?|government|parties)['’]?s?['’]? (?:submissions|arguments)|submissions (?:of|on behalf of)|arguments (?:of|on behalf of)|(?:dissenting|concurring|separate) opinion|(?:joint )?(?:partly )?(?:dissenting|concurring)|votos? particular|court below, parties or a draft\b|speaker not marked\b|advice of the advocate general\b)", re.I)
_COURT = re.compile(rf"^\W*{_NUMBER}(?:fundamentos|fallo|the law|(?:the )?(?:grand chamber|chamber|court)['’]s |findings of|for these reasons|parte dispositiva|on those grounds)", re.I)
# Tribunals of the UK name the parties by their role, and open with a summary. These headings take their whole line, since a text from a PDF has broken lines that begin like them.
_ROLE = r"(?:appellant|claimant|respondent|applicant|employer|employee|landlord|tenant|plaintiff|defendant|notice party|minister|director|prosecution|accused|commissioner|council|authority|hmrc|secretary of state|part(?:y|ie))(?:s['’]|['’]s|['’])?"
_PARTY_LINE = re.compile(
    rf"^\W*{_NUMBER}(?:(?:the )?(?:{_ROLE} )?(?:submissions|arguments|contentions)|(?:the )?{_ROLE} (?:case|grounds(?: of appeal)?)|(?:the )?grounds of appeal(?: and the {_ROLE} submissions)?|(?-i:SUMMARY(?: OF DECISION)?)|tatbestand|abweichende meinung)\W*$", re.I
)
_COURT_LINE = re.compile(
    rf"^\W*{_NUMBER}(?:(?:the |my |our |(?:the )?(?:upper )?tribunal['’]s )?(?:discussion|analysis|reasoning|conclusions?|findings(?: of fact)?|decision|disposal|introduction|reasons(?: for (?:the )?decision)?)(?:(?: and | ?/ ?)(?:conclusions?|analysis|decision))?|(?-i:[^a-z]*\b(?:JUDGE|JUSTICE)\b[^a-z]*)|tenor|(?:entscheidungs)?gründe)\W*$", re.I
)
_SAID_BY = re.compile(r"\b(?:argu|claim(?:s|ed) |submi|contend|alleg|aleg|dissent|minority|voto|opinion|antecedente|recurrente|demandante|according to the (?!court)|tatbestand|sondervotum|abweichende|vorgetragen|geltend|vorbring|vorgebracht|br(?:ingt|achte) vor\b)", re.I)
# Under a heading that `courts` sets above the courts below, an answer that names such a court has said whose words they are.
_BELOW = re.compile(r"^## Court below, parties or a draft\b")
_ADVICE = re.compile(r"^## Advice of the advocate general\b")
_BELOW_NAMED = re.compile(r"\b(?:lower courts?|courts? below|(?:district|appeals?|administrative|county|circuit) court|court of appeal|\w*(?:tingsrätt|hovrätt|länsrätt|förvaltningsrätt|kammarrätt)\w*)\b", re.I)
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
# French administrative decisions, and those of the Conseil constitutionnel since 2016, first tell the procedure and what each side says, and give the court's own reasons from one line on. "Considérant que" opens the reasons in the older form.
_REASONS_FR = re.compile(r"^\W*(?:considérant ce qui suit\W*$|considérant (?:que |qu')|le conseil constitutionnel s['’]est fondé sur ce qui suit\W*$)", re.I)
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
# Decisions of the French ordinary courts. `fr_judicial` writes above each part whose words it holds, as the Cour de cassation marks them. The reasons first repeat the
# judgment under appeal ("Pour rejeter la demande, l'arrêt retient que ..."). Where no part is marked, the pleas stand among the reasons and below the ruling.
_PART_FR = re.compile(r"^## (?P<part>Heading of the decision|Facts and procedure|Pleas of the parties|Reasons of the court|Ruling|Annexed pleas|Part that the source does not name|Text whose parts the source does not mark) \(heading added by Fazan\)$")
_ARREST_FR = re.compile(
    r"\b(?:l'arrêt(?: attaqué)?|le jugement(?: attaqué)?|l'ordonnance(?: attaquée)?|la cour d'appel|le tribunal|les juges du fond)\b[^.;]{0,120}?\b(?:retient|énonce|relève|constate|ajoute|déduit|a (?:\w+ )?(?:retenu|énoncé|relevé|constaté|ajouté|déduit|jugé|estimé))\b", re.I
)
_RIGHT_FR = re.compile(r"\b(?:à bon droit|à juste titre|exactement|souverainement|sans (?:violer|encourir|méconnaître|dénaturer))\b", re.I)
_PLEA_FR = re.compile(r"\b(?:fait|font) grief\b|\breproche(?:nt)? à l'arrêt\b|\bselon le (?:moyen|pourvoi)\b|\balors,? (?:d'une part|d'autre part|en premier lieu|que)\b|^\W*ALORS\b|\bprises? de la violation\b")
_ANNEX_FR = re.compile(r"^\W*(?:moyens? (?:annex[ée]|produit)|(?:premier|deuxième|second|troisième|quatrième|cinquième) moyen de cassation\W*$)", re.I)
# Dutch decisions. `nl_courts` writes the court above the text, which tells whose view "de rechtbank heeft overwogen" is. "Het geschil" and "Het standpunt van ..."
# hold what the parties say. The reasons repeat their claims ("eiser betoogt dat ...") and those of the court below, often as a long quotation after a colon.
_DUTCH = re.compile(r"^## (?P<court>[^\n]+), ECLI:NL:\w+:\d{4}:\w+ \((?P<kind>[^\n]+)\)$", re.M)
_NUMBER_NL = r"^\W*(?:(?:[IVX]+|[A-Z]|\d{1,3}(?:\.\d{1,3})*[a-z]?)[.)]?\s+)?(?:(?:de|het|een|zijn|haar|eerste|tweede|derde|nadere|inhoudelijke|juridische)\s+)*"
_PARTY_NL = re.compile(
    rf"{_NUMBER_NL}(?:standpunt(?:en)?\b|(?:beroeps|cassatie|hoger[- ]?beroeps)?gronden\b|grie(?:f|ven)\b|(?:bewijs)?verwe(?:er|ren)\b|vordering(?:en)?\b(?! (?:van de |tot schadevergoeding|\[?)?benadeelde)|verzoek(?:en|schrift)?\b|klacht(?:en)?\b"
    r"|betoog\b|stellingen\b|argumenten\b|(?:cassatie)?middel(?:en)?\b|geschil\b|ten ?laste ?legging\b|requisitoir\b|pleidooi\b|eis\b|procesverloop\b|(?:verloop van )?(?:de )?procedure\b|(?:verloop van )?(?:het )?geding\b|conclusies? van (?:de )?(?:partijen|advoca))", re.I
)
_COURT_NL = re.compile(
    rf"{_NUMBER_NL}(?:(?:rechts)?overweging(?:en)?\b|be(?:oordeling|spreking)\b|oordeel\b|beslissing\b|feiten\b|vaststaande feiten\b|slotsom\b|conclusie\b|motivering\b|waardering\b|bewezen ?verklaring\b|bewijs\w*|strafbaarheid\b|(?:proces)?kosten\b|inleiding\b|gronden van de beslissing\b"
    r"|toepasselijke\b|wat (?:vindt|oordeelt)\b|ontvankelijkheid\b|beslag\b|vordering(?:en)? (?:van de |tot schadevergoeding )?(?:\[?)?benadeelde)", re.I
)
_AND_ASSESSED_NL = re.compile(r"\ben (?:de |het )?(?:beoordeling|overwegingen|oordeel|bespreking|beslissing|motivering)\b", re.I)
_LOWER_NL = r"rechtbank|kantonrechter|voorzieningenrechter|rechter in eerste aanleg|eerste rechter|gerecht in eerste aanleg"
_SIDES_NL = (
    r"eiser(?:es|s|essen)?|verzoek(?:er|ster)s?|gedaagden?|verwe(?:erders?|erster)|appellant(?:en|e|es)?|geïntimeerden?|verdachten?|raads(?:man|vrouw|lieden)|verdediging|officier van justitie|openbaar ministerie|advocaat-generaal|belanghebbenden?"
)
_WHO_NL = (
    rf"(?:{_SIDES_NL}|(?:belasting)?inspecteur|staatssecretaris|minister|college|burgemeester|uwv|svb|vreemdeling(?:en)?|partijen|de staat|klagers?|klaagster|curator|werkne(?:mer|emster)|werkgever|(?:ver)?huurders?|(?:cassatie)?middel(?:onderdeel)?"
    r"|\[[\w ./-]+\]|hem|haar|hen)"
)
_SAYS_NL = (
    r"(?:betoog(?:t|den?)|betogen|betoogd|stel(?:t|de|den)(?![^.;]{0,50}?\b(?:vast|voorop|de vraag)\b)|(?<!te )(?<!\bstaat )stellen|(?<!niet )(?<!niet is )gesteld(?! (?:of|noch) gebleken)|voer(?:t|en|de|den)\b[^.;]{0,60}?\baan|(?:aan|naar voren )(?:ge)?(?:voerd|bracht)|klaag(?:t|de)|klagen|meen(?:t|de)|menen"
    r"|bestrijdt|verwij(?:t|ten)|bepleit(?:en|te)?|zich\b[^.;]{0,60}?\bop het standpunt(?: gesteld)?|van mening|beweer(?:t|de)|leg(?:t|gen|de)\b[^.;]{0,80}?\bten grondslag|ten grondslag gelegd)"
)
_CLAIM_NL = re.compile(rf"\b{_SAYS_NL}\b[^.;]{{0,80}}?(?:\bdat\b|:)|\bvolgens (?:de |het |een )?{_WHO_NL}(?!\w)", re.I)
_REJECTED_NL = re.compile(r"\b(?:betoog|stelling|standpunt|klacht|verweer|grief|argument|(?:cassatie)?middel|onderdeel [\w.]+)\b[^.;]{0,80}?\bdat\b", re.I)
_AFTER_NL = re.compile(rf"^[^.;]{{0,200}}?\b(?:aldus|zo (?:stelt|betoogt)|volgens) (?:de |het )?{_WHO_NL}(?!\w)", re.I)
_TERMS_NL = re.compile(r"\b(?:terecht|met juistheid|op goede gronden|met recht)\b", re.I)
_WRONG_NL = re.compile(r"\bten onrechte|\b(?:niet|zonder) (?:terecht|goede gronden)|\bmiskend|\bonjuist|\bonbegrijpelijk|\bblijk van een onjuiste", re.I)
# Here the court answers, inside the sentence that began with the claim.
_TURN_NL = re.compile(r", (?:maar|doch) (?:dit|deze?|die|daar\w+|(?:hij|zij) miskent|het betoog|de (?:afdeling|rechtbank|raad)|het hof)\b|\b(?:voor )?onjuist\b|\b(?:faalt|falen|slaagt|slagen|tref(?:t|fen) geen doel|geen doel tref(?:t|fen)|niet opgaa(?:t|n)|wordt verworpen|worden verworpen|kan niet worden gevolgd|leidt niet tot|baat (?:hem|haar|hen) niet|volgt (?:de rechtbank|het hof|de afdeling))\b|, (?:oordeelt|overweegt) ", re.I)
# "Als een huurder stelt dat ..." is a rule of the court, and after "anders dan eiser betoogt" it gives its own view.
_IF_NL = re.compile(r"\b(?:(?:als|indien|wanneer|zodra|tenzij) (?:een|iemand|\w+en)|anders dan|zoals|evenals|naar)\b[^.;,]*$", re.I)
_VIEW_NL = r"(?:oordeelt|overweegt|is van oordeel|stelt (?:vast|voorop)|acht|verwerpt|volgt|concludeert|komt tot)"
_NAMED_NL = re.compile(rf"\b(?:applicant|claimant|plaintiff|defendant|appellant|respondent|prosecut\w*|defence|{_SIDES_NL}|betoog\w*|voer(?:t|de) aan|standpunt)\b", re.I)
_BELOW_TOLD = re.compile(r"\b(?:lower courts?|courts? below|first instance|district court|rechtbank|kantonrechter)\b", re.I)
_APPEAL_TOLD = re.compile(r"\b(?:courts? of appeal|appeals? courts?|gerechtshof|het hof)\b", re.I)
_ADVICE_TOLD = re.compile(r"\b(?:advocates?[- ]general|advoca(?:at|ten)[- ]generaal|procureur[- ]generaal|procurator general|A-?G|conclusie|advice|advised?|opinion)\b", re.I)
# US cases. `us_cases` writes above each part whose words it holds. A paragraph that says "opinion" or "argued" does not tell that the words are a dissent, so only the
# name of the part does, and not beside "the court held".
_US_PART = re.compile(r"^## (?P<part>Opinion of the court|Plurality opinion|Concurrence in part and dissent in part|Concurrence|Dissent|Other part \([^)\n]*\))(?P<who>: [^\n]*)? \[part marked by Caselaw Access Project\]$")
_US_TOLD = {"Plurality opinion": r"\bplurality\b", "Concurrence": r"\bconcur", "Dissent": r"\bdissent", "Concurrence in part and dissent in part": r"\b(?:dissent|concur)"}
_US_HELD = re.compile(r"\b(?:court|majority|judges|justices)\b(?: \w+){0,2}? (?:held|holds?|said|says?|ruled|rules?|found|finds?|decided|decides?|concluded|concludes?|stated|states?|explained|explains?|wrote|writes?|reasoned)\b", re.I)
# Irish decisions, one judgment of a judge at a time: `ie_courts` says at its top when it is a dissent, or when nothing shows that the majority agreed.
_IRISH = re.compile(r"^## (?P<how>Dissent or disagreement|Judgment of one judge of several), (?P<who>.+) \(heading added by Fazan\)$")
_IRISH_TOLD = re.compile(r"\b(?:dissent|disagree|minority)", re.I)
_IRISH_ONE_TOLD = re.compile(r"\b(?:dissent|disagree|minority|concurring|separate (?:judgment|opinion))", re.I)
# Decisions of US courts, laid out by `us_reports`: each opinion under a heading of its own, and what an answer has to call it.
_US_COURT_PART = re.compile(rf"^## (?P<who>{'|'.join(re.escape(x) for x in us_reports.SPEAKERS.values())})(?= —|:|$)", re.M)
_US_SAID = {
    "syllabus": re.compile(r"\bsyllabus|\bheadnote|\bcounsel\b|\breporter of decisions", re.I),
    "front": re.compile(r"\bsummary\b|\bsyllabus\b|\bcounsel\b|\bcaption\b", re.I),
    "argument": re.compile(r"\bargu(?:ed|es|ment)|\bcounsel\b|\bstatement of (?:the case|facts)", re.I),
    "plurality": re.compile(r"\bplurality|\bjoint opinion", re.I),
    "concurrence": re.compile(r"\bconcurr", re.I),
    "judgment": re.compile(r"\bconcurr", re.I),
    "partly": re.compile(r"\bconcurr|\bdissent", re.I),
    "dissent": re.compile(r"\bdissent", re.I),
    "statement": re.compile(r"\bstatement\b|\bstatement of justice", re.I),
    "separate": re.compile(r"\bseparate(?:ly)?\b|\bconcurr|\bdissent|\bplurality", re.I),
    "chambers": re.compile(r"\bin chambers\b|\bcircuit justice\b|\bsingle justice\b", re.I),
}
_US_COURT_SAID = re.compile(r"\b(?:court|majority|justices|judges|panel)\b(?: \w+){0,3}? (?:held|holds|ruled|rules|said|says|found|finds|concluded|concludes|decided|decides|explained|explains|wrote|writes|stated|states|reasoned|recognized|recognised)\b", re.I)
# Judgments of the EU courts, in English, Spanish and French. The questions of the national court stand below a line that ends with a colon ("decided to refer the
# following questions"), up to the next numbered paragraph. The heading alone does not tell: "The questions referred for a preliminary ruling" opens in some
# judgments the questions, and in others the answer of the Court. The Court then repeats each question: "the referring court asks, in essence, whether ...".
_EU_OPENS = re.compile(
    r"^(?!.*\b(?:answer|respon[ds]|respuesta|répon|rules|declara|dit pour droit)).*(?:\bquestions?\b.*\b(?:following|as follows|refer(?:red|s)?|worded)\b|\b(?:following|refer(?:red|s)?|submitted)\b.*\bquestions?\b"
    r"|\bcuesti(?:ón|on|ones)\b.*\b(?:siguientes?|redactadas)\b|\bsiguientes?\b.*\bcuesti(?:ón|on|ones)\b|\bquestions?\b.*\b(?:suivantes?|libellées?)\b|\bsuivantes?\b.*\bquestions?\b).*:\W*$", re.I
)
_EU_NUMBER = r"^\W*(?:(?:[IVX]+|[A-Z]|\d{1,2})\s?[.)–—-]\W*)?"
_EU_PARTY = re.compile(
    rf"{_EU_NUMBER}(?:(?:main |principal )?(?:arguments?|submissions|observations|contentions) (?:of|by|submitted by|put forward by)\b|forms? of order sought\b|(?:principales )?(?:alegaciones|argumentos|argumentaci[oó]n|observaciones) (?:formulad[ao]s por |presentad[ao]s por |de )"
    r"|pretensiones de las partes\b|(?:principaux )?(?:arguments?|argumentation|observations) (?:de |des |du |d['’]|présentée?s par )|conclusions des parties\b|moyens et arguments\b|observaciones escritas\b)", re.I
)
_EU_COURT = re.compile(
    rf"{_EU_NUMBER}(?:findings\b|assessment\b|appraisal\b|(?:the )?court['’]s\b|consideration of\b|examination of\b|apreciaci[oó]n\b|appr[eé]ciation\b|(?:decision on )?costs?\b|costas\b|(?:sur les )?d[eé]pens\b|on those grounds\b|en virtud de todo lo expuesto\b|par ces motifs\b"
    r"|substance\b|merits\b|admissibility\b|grounds\b|law\b|fundamentos de derecho\b|en droit\b|motifs\b|fallo\b|operative part\b|dispositif\b|sobre\b|sur\b|quant\b|en cuanto\b|(?:the )?(?:first|second|third|fourth|fifth|sixth|single)\b.*\b(?:questions?|pleas?|grounds?|parts?|complaints?)\b)", re.I
)
_EU_JUDGMENT = re.compile(r"^\W*(?:judgment|sentencia|arrêt|the court|el tribunal de justicia|la cour)\b[^.]*$", re.I)
_EU_FACTS = re.compile(
    rf"{_EU_NUMBER}(?:.*\b(?:dispute|proceedings|facts)\b.*\bquestions?\b.*|(?:the )?questions? referred\b.*|(?:the )?(?:dispute in the )?main proceedings|(?:the )?facts\b.*|(?:.*\b(?:litigios?|procedimiento|hechos)\b.*\b)?cuesti(?:ón|on|ones) prejudicial(?:es)?|(?:hechos|litigio)\b.*"
    r"|(?:.*\b(?:litiges?|faits|procédure)\b.*\b)?(?:les )?questions? préjudicielles?|(?:le |les )?(?:litiges?|faits)\b.*)\W*$", re.I
)
_EU_REPORT = re.compile(r"^\W*(?:report for the hearing|informe para la vista|rapport d['’]audience)\b", re.I)
# Somebody has to ask: "it is for the referring court to determine whether ..." and "the question whether ... is to be assessed by ..." are the Court's own rules.
_EU_WHETHER = re.compile(
    r"\b(?:questions?|(?:referring|national) courts?|that court)\b.{0,200}?\b(?:asks?|asked|asking|seeks?|seeking|wishes to|wish to|enquires?|inquires?|raises the question|wonders?|harbours? doubts|is uncertain)\b.{0,200}?\bwhether\b"
    r"|\b(?:cuesti(?:ón|on|ones)|remitente|jurisdiccional(?:es)? nacional(?:es)?|juez nacional|dicho (?:órgano|tribunal))\b.{0,200}?\b(?:preguntan?|piden?|solicitan?|desean?|pretenden?|plantean?|quieren?)\b.{0,200}?\bsi\b"
    r"|\b(?:questions?|juridictions? de renvoi|juridictions? nationales?|juge (?:national|de renvoi)|cette juridiction)\b.{0,200}?\b(?:demande(?:nt)?(?! d(?:e|’|'))|invit\w+ [àa] dire|cherche(?:nt)?|souhaite(?:nt)?|vise(?:nt)? à|interroge(?:nt)?|pose)\b.{0,200}?\b(?:si\b|s['’](?=ils?\b))", re.I
)
# Here the Court takes the word again, inside the sentence that began with the question: "With regard to the question whether ..., it should be observed that ...".
_EU_TURN = re.compile(
    r"\bit (?:must|should|may|can|has to) (?:first |also |therefore |however |thus )?be (?:\w+ )?(?:observed|noted|recalled|borne|held|stated|pointed|remembered|answered|found|concluded)|\bit (?:is (?:necessary|appropriate|important|settled|sufficient|clear|apparent)|follows|suffices)\b|\bsuffice it\b|\bthe Court (?:has|finds|considers|notes|held|holds)\b"
    r"|\b(?:procede|basta|cabe|es preciso|hay que|debe|ha de) (?:se(?:ñalar|r)|recordar|observar|declarar|destacar|responder|considerar)\w*|\bel Tribunal de Justicia (?:ha|considera|declar)\w*|\bresulta que\b"
    r"|\bil (?:convient|importe|suffit|y a lieu) (?:de|d['’])|\bil (?:ressort|résulte|découle)\b|\bforce est\b|\bla Cour (?:a|considère|juge)\b", re.I
)
_EU_VIEW = re.compile(
    r"\b(?:(?:referring|national|that) court (?:\w+ ){0,2}?(?:states?|considers?|observes?|takes the view|is of the (?:opinion|view)|notes?|points? out|explains?|submits?|indicates?|expresse[sd] doubts|stated|observed|considered)|according to the (?:referring|national) court|in the view of the (?:referring|national) court"
    r"|(?:remitente|jurisdiccional nacional|dicho órgano jurisdiccional) (?:\w+ ){0,2}?(?:considera|estima|señala|indica|expone|alberga|observa|opina|afirma|destaca|precisa)|según el (?:órgano jurisdiccional|tribunal|juzgado|juez) (?:remitente|nacional)"
    r"|(?:juridiction de renvoi|juridiction nationale|cette juridiction) (?:\w+ ){0,2}?(?:considère|estime|indique|relève|expose|précise|observe|nourrit|se demande|souligne)|selon la juridiction (?:de renvoi|nationale))\b", re.I
)
_EU_HELD = re.compile(
    r"(?<!referring )(?<!national )(?<!lower )(?<!spanish )\b(?:court(?: of justice)?|judges|cjeu|ecj|judgment|ruling)\b(?: \w+){0,3}? (?:held|holds|ruled|rules|answer(?:ed|s)|decided|found|finds|said|says|stated|states|concluded|confirmed|declared|explained|clarified|established)\b"
    r"|\b(?:tribunal(?: de justicia)?(?! remitente)|tjue|sentencia)\b[^.]{0,25}?\b(?:declar|resolv|respond|afirm|dij|dic|sostuv|fall|consider|establec|señal|conclu)\w*|\b(?:la cour|cjue|l['’]arrêt)\b[^.]{0,25}?\b(?:jug|dit|décid|répond|déclar|affirm|considér|statu|estim|conclu)\w*", re.I
)
# Who asks, or whose argument it is, in the words of an answer. The second group counts only where the answer does not say that the Court held the words.
_EU_ASKED = re.compile(
    r"\b(?:ask(?:s|ed|ing)?|whether|wanted to know|referring court|national court|remitente|pregunt\w*|juridiction de renvoi|demand(?:e|é|ait)|interrog\w*)\b", re.I
), re.compile(r"\b(?:questions?|refer(?:red|ence)|cuesti(?:ón|ones)|plante\w*|posé\w*)\b", re.I)
_EU_ARGUED = re.compile(
    r"\b(?:argu(?:es?|ed|ments?|ing)|submi(?:ts?|tted|ssions?)|claim(?:s|ed)|contend(?:s|ed)?|alleg(?:es?|ed)|maintain(?:s|ed)?|(?:according to|in the view of|según|selon) (?:the |la |el |los |las |le |les |l['’])?(?:\w+ ){0,2}?(?:commission|governments?|applicants?|appellants?|claimants?|defendants?|part(?:y|ies)|comisión|gobiernos?|demandantes?|demandad[ao]s?|recurrentes?|partes?|gouvernements?|requérante?s?|défende\w+|parties)|aleg\w+|sost(?:iene|uvo)\w*|aduc\w+|soutien\w*|soutenu|f(?:ai|on)t valoir)\b", re.I
), re.compile(r"\b(?:arguments?|part(?:y|ies)|partes?|parties)\b", re.I)
_WEEKDAYS = {name: n % 7 for n, name in enumerate("monday tuesday wednesday thursday friday saturday sunday lunes martes miércoles jueves viernes sábado domingo lunes martes miercoles jueves viernes sabado domingo lundi mardi mercredi jeudi vendredi samedi dimanche".split())}
# "7 September 2025", "7 September of 2025", "7 de septiembre del año 2025": without its year a wrong date would be read with the right one.
_OF_YEAR = r",?\s+(?:(?:of|in|del?|en)\s+)?(?:(?:(?:the|el)\s+)?(?:year|año)\s+|l['’]année\s+)?"
_DAY = re.compile(rf"\b(?:({'|'.join(_WEEKDAYS)}),?\s+)?(?:the |el |le )?(\d{{1,2}})(?:st|nd|rd|th|er|º)?\s+(?:de\s+)?({'|'.join(MONTHS)})\b(?:{_OF_YEAR}(\d{{4}}))?", re.I)
# "Article 5 may be extended": the verb, not the month. Only a small "may" without a year, after the number of a provision or before "be" or "have".
_NUMBERED_PART = r"\d{1,4}[a-z]?(?:\(\w{1,5}\)){0,4}"
_MAY = re.compile(
    r"((?:\b(?i:articles?|arts?\.?|(?:sub)?sections?|ss?\.|(?:sub)?paragraphs?|paras?\.?|rules?|regulations?|regs?\.?|clauses?|chapters?|parts?|points?|schedules?|annex(?:es)?)|§{1,2})\s{0,3}"
    rf"(?:(?:{_NUMBERED_PART},\s{{0,3}}){{0,20}}{_NUMBERED_PART},?\s{{0,3}}(?:and|or|to|-|–)\s{{0,3}})?\d{{1,2}}\s{{1,3}})may\b(?!,?\s+(?:of\s+)?\d{{4}}\b)"
    r"|(\b\d{1,2}\s{1,3})may\b(?=\s+(?:(?:not|only|also|still|then|therefore|never)\s+)?(?:be|have)\b)"
)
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


# Korean sets "not" at the end of a sentence, and an exception into the next one. Its laws hold Chinese characters too, so this is asked before Japanese.
_HANGUL = re.compile(r"[가-힣]")
_NOT_KOREAN = re.compile(r"아니\s?(?:한다|하다|된다|하며|하고|할|한)|못\s?(?:한다|하며|하고)|없(?:다|으며|고)|않(?:는다|으며|고)|제외(?:한다|하고)|한정(?:한다|하여)")


def _left_out_korean(skipped: str, after: str) -> str:
    """The "not" or the exception that a Korean quotation leaves out, in what it skips or behind it."""
    if found := _NOT_KOREAN.search(skipped) or re.search("다만", skipped):
        return skipped[max(0, found.start() - 30) : found.start() + 60].strip()
    rest, _, following = after.partition(". ") if not after.startswith(".") else ("", "", after[1:])
    if found := _NOT_KOREAN.search(rest) or re.search("다만", rest):
        return rest[max(0, found.start() - 30) : found.start() + 60].strip()
    return following.strip()[:90] if re.match(r"\s*(?:다만|그러하지 아니)", following) else ""


def of_sentence(before: str, after: str) -> tuple[str, str]:
    """What stands before and after a quotation in its own sentence."""
    return re.split(rf"{_SHORT}[.;:] ", before, flags=re.I)[-1], re.split(rf"{_SHORT}[.;:](?: |$)", after, maxsplit=1, flags=re.I)[0]


def of_quotation(body: str, quote: str, line: int, told: str) -> str:
    """Whether the sentence quoted says "no" just before the quotation, or goes on with an exception after it. `told`: all quotations of the answer."""
    before, skipped, after = around(body, quote, line)
    if _HANGUL.search(quote) or japanese.WRITTEN.search(quote):
        left = _left_out_korean(skipped, after) if _HANGUL.search(quote) else japanese.left_out(quote, skipped, after)
        return f"the sentence says more than this quotation, with \"{left}\". Say it if it touches the case: {cut(quote)}" if left and flat(left[:12]) not in told else ""
    head, rest = of_sentence(before, after)
    if no := _NO_BEFORE.search(head):
        return f"the words just before this quotation are \"{no[0].strip()}\", and the answer leaves them out: {cut(quote)}"
    if left := _GOES_ON.search(skipped[:160]) or _NO_BEFORE.search(skipped):
        return f"the part left out with [...] holds \"{skipped[max(0, left.start() - 60):left.start() + 160].strip()}\". Say it if it touches the case: {cut(quote)}"
    if (more := _GOES_ON.search(rest)) and rest[more.start() : more.start() + 40].rstrip(".;: ") not in told:
        return f"the sentence goes on after this quotation, with \"{rest[max(0, more.start() - 60):more.start() + 160].strip()}\". Say it if it touches the case: {cut(quote)}"
    return ""


def of_line_end(body: str, quote: str, line: int) -> str:
    """Whether the quotation has a word that a line end of the PDF cuts, where nothing told if its hyphen belongs to it."""
    found = cut_words(body, quote, line)
    return f"the PDF cuts {', '.join(found)} at the end of a line, and the text does not tell whether the hyphen belongs to the word. Look at the page: {cut(quote)}" if found else ""


def of_label(label: str, body: str, line: int, quote: str) -> str:
    """Whether a link names another article than the one its words stand in."""
    here = re.match(r"### \S+ — (?:Art(?:[ií]culo|icle|ikel|icolo|igo)|§|Section) ?(\d+)|### \S+ Article (\d+)|### art(\d+)\S* — 第", passages.at(passages.read(body), line).heading)
    named = re.findall(r"\d+", " ".join(_ARTICLES.findall(label)))
    if re.search(r"\d\s*(?:to|a|-|–)\s*\d", label):
        return ""  # a range
    if here and named and (number := here[1] or here[2] or here[3]) not in named:
        return f"the link says \"{label}\", but these words stand in Article {number}: {cut(quote)}"
    return ""


# "paragraph 24", "paras 24 to 27", "§ 24", "apartado 24", "point 24", "Rn. 24": the place in a judgment that an answer names.
_PINPOINT = re.compile(
    r"(?:\b(?:paragraphs?|paras?|points?|apartados?|apdos?|párrafos?|párrs?|puntos?|Rn|Rz|Randnr|Randnummern?|Randziffern?|Tz)\b\.?|[§¶]{1,2})\s*"
    r"(\d{1,4}(?![\d/]|[a-z]\b|\.\d|\s?%)(?:\s*(?:,|-|\b(?:to|and|y|al?|et|à|und|bis)\b|&)\s*(?:(?:paragraphs?|paras?|points?|apartados?|puntos?|§)\.?\s*)?\d{1,4}(?![\d/]|[a-z]\b|\.\d))*)", re.I
)
# "Article 3, paragraph 1", "paragraph 1 of Article 3", "§ 24 BGB", "point 2 of the operative part": places in a law, or in another text.
_IN_A_LAW = re.compile(
    r"\b(?:art(?:icles?|[ií]culos?|s?\.)?|artikel[ns]?|section|annex|anexo|annexe|directive|directiva|regulation|reglamento|règlement|charter|carta|charte|schedule|recital)\s*[\w()./-]*(?:\s+\w{1,3})?[\s,(]*$", re.I
)
_OF_ANOTHER = re.compile(
    r"^\s*(?:\([a-z0-9]+\)\s*)?,?\s*(?:(?:of|in|to) (?:the |that |its |this |his |her )?(?:same )?(?:articles?|directive|regulation|charter|treaty|protocol|annex|convention|act|law|code|operative part|contract|opinion|report|judgment (?:under|in|of|delivered)|ruling (?:in|of)|order (?:for|of|in)|decision|case)\b"
    r"|del? (?:l[ao]s? |este |dicho |mismo )?(?:art[ií]culo|directiva|reglamento|carta|tratado|anexo|ley|c[oó]digo|fallo|contrato|conclusiones|sentencia (?:recurrida|de|dictada)|auto|asunto)\b"
    r"|(?:de |du |des )(?:la |l['’]|cet |ce )?(?:article|directive|règlement|charte|traité|annexe|loi|code|dispositif|contrat|conclusions|arrêt (?:attaqué|du|de|rendu)|affaire)\b|Abs\.|Nr\.|Satz\b|(?-i:[A-ZÄÖÜ][A-Za-zäöü]*[GBOV])\b)", re.I
)
_CASE_NAMED = re.compile(r"\b[CTF]\s?[-\u2010-\u2015]\s?(\d{1,4}/\d{2})\b")
_CLAUSE_END = re.compile(r"[;:]|\b(?:and|but|while|whereas|y|pero|mientras|et|mais|tandis|und|aber)\b", re.I)
_PIN_SENTENCE = re.compile(r"(?i:(?<!\bpara)(?<!\bparas)(?<!\brn)(?<!\bno)(?<!\bart)(?<!\bv))[.!?][\"')\]]* (?=[^\W\d_a-zß-öø-ÿ]|\")")


def _numbers_named(text: str, own: str, sign: bool) -> list[set[int]]:
    """The paragraph numbers that each pinpoint of these words names. own: the case that is quoted, "49/14"; a number behind another case is not of this one."""
    out = []
    for m in _PINPOINT.finditer(text):
        before = text[max(0, m.start() - 60) : m.start()]
        cases = _CASE_NAMED.findall(before)
        if m[0][0] in "§¶" and not sign or _IN_A_LAW.search(before) or _OF_ANOTHER.match(text[m.end() :]) or own and cases and own not in cases:
            continue
        named: set[int] = set()
        for first, last in re.findall(r"(\d+)(?:\s*(?:-|\b(?:to|al?|à|bis)\b)\s*(?:[^\W\d]+\.?\s*)?(\d+))?", m[1]):
            named |= set(range(int(first), min(int(last), int(first) + 200) + 1)) if last else {int(first)}
        out.append(named)
    return out


def _named_beside(paragraph: str, quote: str, own: str, sign: bool) -> list[set[int]]:
    """The paragraph numbers named in the sentence of a quotation, and nearer to it than to another quotation."""
    text, words = flat(re.sub(r"^[ \t]*>", "", paragraph, flags=re.M)), flat(quote)
    if (at := text.find(words)) < 0:
        return []
    before = _PIN_SENTENCE.split(text[:at].rstrip("\"'( "))[-1]
    after = _PIN_SENTENCE.split(text[at + len(words) :].lstrip("\"'.,"))[0]
    if '"' in before:  # `"A" (para 24), and in para 42 "B"`
        before = _CLAUSE_END.split(before.rpartition('"')[2])[-1]
    if '"' in after:
        after = _CLAUSE_END.split(after.partition('"')[0])[0]
        if (found := _PINPOINT.search(after)) and found.start() > len(after) - found.end():
            after = ""
    return _numbers_named(before, own, sign) + _numbers_named(after, own, sign)


def _listed(numbers: set[int]) -> str:
    some = sorted(numbers)
    if len(some) == 1:
        return f"paragraph {some[0]}"
    if len(some) > 2 and some[-1] - some[0] == len(some) - 1:
        return f"paragraphs {some[0]} to {some[-1]}"
    return f"paragraphs {', '.join(map(str, some[:-1]))} and {some[-1]}"


def of_paragraph(body: str, places: list[tuple[int, int]], quote: str, paragraph: str, label: str, *, celex: str = "", sign: bool = False) -> str:
    """Whether an answer names another paragraph of a judgment than the one its quotation stands in. places: (first, last line) of the words.
    sign: "§ 24" is a paragraph of a judgment here, and not of a law.

    Silent when the publisher prints no numbers, and when it cannot be told that the number is wrong."""
    numbered = numbering(body)
    case = re.match(r"6\d\d(\d\d)[A-Z]{2}(\d{4})", celex)
    own = f"{int(case[2])}/{case[1]}" if case else ""
    claims = numbered.first and (_numbers_named(flat(label), own, sign) or _named_beside(paragraph, quote, own, sign))
    if not claims or not places:
        return ""
    known: set[int] = set()
    unsure = False
    for first, last in places:
        starts, ends = numbered.at(first), numbered.at(last)
        if not starts and first >= numbered.end and not numbered.closed:
            return ""  # another text with numbers of its own, such as a dissent
        if any(claim & {*starts, *ends} for claim in claims):
            return ""
        unsure |= len(starts) > 1
        known |= set(starts) if len(starts) == 1 else set()
    where = f"in {_listed(known)}" if known else "in another one, and the numbers in the text do not tell which" if unsure else "outside the numbered paragraphs, such as in a summary or in the operative part"
    return f"the answer names {' and '.join(dict.fromkeys(map(_listed, claims)))} of the judgment, but these words stand {where}: {cut(quote)}"


# The parts of the rulings of Estonia's Supreme Court ("MENETLUSOSALISTE PÕHJENDUSED") and of Czech courts ("II. Dovolání a vyjádření k němu").
_PARTY_EAST = re.compile(
    rf"{_NUMBERED}(?:asjaolud ja [\w ]*käik|(?:menetlusosaliste|(?:kassatsiooni)?menetluse poolte|poolte) (?:põhjendused|seisukohad)|(?:maa|haldus|ringkonna)kohtu (?:lahend|otsus|määrus)\w*\b[^.]*"
    r"|(?:dosavadní |předchozí )?(?:průběh|vymezení) (?:řízení|věci)\b[^.]*|(?:obsah )?(?:kasační stížnost|dovolání|žalob)\w*(?: a vyjádření\b[^.]*)?|vyjádření \w+\b[^.]*|rozhodnutí (?:krajského|městského|odvolacího) soudu\b[^.]*)\W*$", re.I
)
_COURT_EAST = re.compile(
    rf"{_NUMBERED}(?:(?:\w*kolleegiumi|üldkogu|riigikohtu)(?: \w+)? seisukoht|resolutsioon|riigikohus (?:otsustab|määrab)"
    r"|(?:právní )?(?:posouzení|hodnocení|úvahy)\b[^.]*(?:soudem|soudu)|(?:přípustnost|důvodnost)\b[^.]*|závěr\b[^.]*|náklady řízení)\W*$", re.I
)


def _by_party(line: str) -> bool:
    return bool(_PARTY_EAST.match(line) or _PARTY.match(line) or _PARTY_LINE.match(line) or _PARTY_DE.match(line))


def _by_court(line: str) -> bool:
    return bool(_COURT_EAST.match(line) or _COURT.match(line) or _COURT_LINE.match(line) or _COURT_DE.match(line))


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


def _of_french_courts(lines: list[str], parts: dict[int, str], places: list[int], quote: str, told: str) -> str:
    """`of_speaker` for a decision that `fr_judicial` saved."""
    if _SAID_BY.search(told) or _NAMED_FR.search(told) or re.search(r"\bpleas?\b|\bpleaded\b|\bcourts? of appeal\b|\bappeals? courts?\b", told, re.I):
        return ""
    found = []
    for n in places:
        part = next((parts[above] for above in range(n, -1, -1) if above in parts), "")
        text = flat(lines[n])
        before = re.split(r"(?<=[^\W\d_]{3})[.;] (?=[A-ZÀ-Ý])", text.partition(flat(quote)[:40])[0] + flat(quote)[:1])[-1][:-1]
        said = before + flat(quote)
        reported = (_reported_fr(lines, n, quote) or bool(_ARREST_FR.search(said))) and not (_RIGHT_FR.search(said) and not _CLAIM_FR.search(said))
        if part.startswith("Text whose"):
            reported = reported or bool(_PLEA_FR.search(text)) or any(_ANNEX_FR.match(line) for line in lines[: n + 1])
        elif part not in ("Reasons of the court", "Ruling"):
            found.append(f"these words stand under \"{part}\", so they may not be the court's own: {cut(quote)}")
            continue
        if not reported:
            return ""
        found.append(f"the judgment seems to report here what a party or the court below said, and not its own view: {cut(quote)}")
    return found[0] if found else ""


def _heading_nl(line: str, below: str, supreme: bool) -> str:
    """Whose words stand under this heading of a Dutch decision: "party", "below", "court", or "" when it tells nothing."""
    words = line.removeprefix("## ").strip()
    if len(words) > 120 or words.endswith((";", ",", ":")) or re.search(r"[a-z]{3}\.$", words):
        return ""
    if below and re.match(rf"{_NUMBER_NL}(?:(?:bestreden|aangevallen) (?:uitspraak|arrest|vonnis|beschikking)\b|(?:oordeel|uitspraak|overwegingen|vonnis|arrest|beslissing) (?:van )?(?:de |het )?{below}\b)", words, re.I):
        return "below"
    if supreme and re.match(rf"{_NUMBER_NL}conclusie\b", words, re.I):  # of the advocate general; before 2013 it could be printed with the judgment
        return "party"
    if _COURT_NL.match(words):
        return "court"
    if _PARTY_NL.match(words):
        return "court" if _AND_ASSESSED_NL.search(words) and not re.match(rf"{_NUMBER_NL}standpunt", words, re.I) else "party"
    return ""


def _reported_nl(lines: list[str], line: int, quote: str, below: str) -> bool:
    """Whether a paragraph of Dutch reasons gives here what a party or the court below said, or a claim that the court rejects."""
    text, quote = flat(lines[line]), flat(quote)
    head, found, rest = text.partition(quote if quote in text else quote[:40])
    before = re.split(r"(?<=[^\W\d_]{3})[.;] (?=[A-ZÀ-Ý\[])", head + quote[:1])[-1][:-1] if found else ""
    after = re.split(r"[.;](?: |$)", rest)[0]
    said = before + quote
    judged = re.compile(
        rf"\b{below}\b[^.;]{{0,200}}?\b(?:geoordeeld|overwogen|vastgesteld|aangenomen|beslist|geconcludeerd|oordeelde|overwoog|oordeelt|overweegt)\b[^.;]{{0,60}}?(?:\bdat\b|:)|\boordeel van (?:de |het )?{below}\b[^.;]{{0,40}}?\bdat\b", re.I
    ) if below else None
    for pattern in filter(None, (_CLAIM_NL, _REJECTED_NL, judged)):
        for told in list(pattern.finditer(said))[-1:]:
            if _TURN_NL.search(said, told.end()) or pattern is _REJECTED_NL and re.search(r"\bmiskent\b", told[0]) or pattern is _CLAIM_NL and _IF_NL.search(said[: told.start()]):
                return False
            if pattern is judged:
                return not (_TERMS_NL.search(told[0]) and not _WRONG_NL.search(told[0])) and not _WRONG_NL.search(quote)
            return not (_TERMS_NL.search(told[0]) and not _WRONG_NL.search(told[0]))
    if _AFTER_NL.search(after):
        return True
    # A long quotation, or a list, belongs to the line that opens it with a colon.
    starts = lambda x: x[:1] == '"' or x[:1] == "'" and not re.search(r"'(?!\w)", x[1:])  # noqa: E731
    open_ended = lambda x: starts(x) and (x[0] == "'" or x.count('"') % 2 == 1)  # noqa: E731
    above = [flat(x) for x in lines[:line] if x.strip()][-20:]
    entry = re.compile(r"(?:[-–•]|[a-z]{1,4}[.)]|\([a-z]+\)) ")
    if entry.match(text):
        opening = next((x for x in reversed(above) if not entry.match(x)), "")
    elif re.match(r"\d{1,2}\. ", text):  # an entry of a list that begins with 1, or a paragraph of the reasons: "49. "
        rows = [*above, text]
        first = next((n for n in reversed(range(len(rows))) if not re.match(r"(?!1\. )\d{1,2}\. ", rows[n])), 0)
        opening = rows[first - 1] if first and rows[first].startswith("1. ") else ""
    elif text[:1] in ("'", '"'):
        opening = above[-1] if above else ""
    else:
        opening = ""
        for n in reversed(range(len(above))):
            if above[n].startswith("#") or re.search(r"[\"']\W*$", above[n]):
                break
            if open_ended(above[n]):
                opening = above[n - 1] if n else ""
                break
    last = re.split(r"(?<=[^\W\d_]{3})[.;] ", opening)[-1]
    if not opening.endswith(":"):
        return False
    return bool(_CLAIM_NL.search(last) or _REJECTED_NL.search(last) or below and re.search(rf"\b{below}\b", last, re.I) and not re.search(r"\bniet onderkend\b", last))


def _of_dutch(lines: list[str], named: re.Match[str], places: list[int], quote: str, told: str) -> str:
    """`of_speaker` for a text that `nl_courts` saved."""
    if named["kind"].startswith("Conclusie"):
        return "" if _ADVICE_TOLD.search(told) else f"these words are the advice of an advocate general (conclusie), not of the court: say so in the answer: {cut(quote)}"
    court = named["court"]
    supreme = court == "Hoge Raad"
    first, appeal = court.startswith(("Rechtbank", "Kantongerecht", "Gerecht in")), "hof" in court.lower()
    below = "" if first else f"(?:{_LOWER_NL})" if appeal else f"(?:{_LOWER_NL}|(?:gerechts)?hof)"
    if _SAID_BY.search(told) or _NAMED_NL.search(told) or supreme and _ADVICE_TOLD.search(told) or below and (_BELOW_TOLD.search(told) or not appeal and _APPEAL_TOLD.search(told)):
        return ""
    own = r"rechtbank|kantonrechter|voorzieningenrechter|politierechter" if first else "hof" if appeal else "hoge raad" if supreme else "afdeling|raad|college"
    speaks = re.compile(rf"\b(?:{own})\b(?: \w+){{0,3}}? {_VIEW_NL}\b|\b{_VIEW_NL} (?:de|het) (?:{own})\b|\boordeel van (?:de|het) (?:{own})\b", re.I)
    under = ""
    for line in places:
        if _reported_nl(lines, line, quote, below):
            under = under or "reported"
            continue
        by, heading = next(((who, x) for x in reversed(lines[: line + 1]) if (who := _heading_nl(x, below, supreme))), ("", ""))
        if by not in ("party", "below") or speaks.search(quote):
            return ""
        under = heading
    if under == "reported":
        return f"the judgment seems to report here what a party or the court below said, and not its own view: {cut(quote)}"
    return f"these words stand under \"{under.removeprefix('## ').strip()[:60]}\", so they may not be the court's own: {cut(quote)}" if under else ""


def _of_us(parts: dict[int, re.Match[str]], places: list[int], quote: str, told: str) -> str:
    """`of_speaker` for a text that `us_cases` saved."""
    under = [next((parts[n] for n in sorted(parts, reverse=True) if n <= line), None) for line in places]
    if any(part is None or part["part"] not in _US_TOLD for part in under):
        return ""
    named = under[0]
    if any(re.search(_US_TOLD[part["part"]], told, re.I) for part in under) and not _US_HELD.search(told):
        return ""
    return f"these words stand under \"{named['part']}{named['who'] or ''}\", so they are not the court's own: say in the answer whose they are: {cut(quote)}"
def _of_us_court(lines: list[str], places: list[int], quote: str, paragraph: str) -> str:
    """`of_speaker` for a decision that `us_reports` or `us_courts` laid out: a heading before each opinion says whose it is, and the answer has to say it too."""
    told, found = flat(paragraph), ""
    before = told.partition(flat(quote)[:40])[0] if flat(quote)[:40] in told else told
    for line in places:
        named = next((m for x in reversed(lines[: line + 1]) if (m := _US_COURT_PART.match(x))), None)
        kind = next((k for k, name in us_reports.SPEAKERS.items() if named and name == named["who"]), "")
        if kind in us_reports.THE_COURT:
            return ""
        speaker = list(_US_SAID[kind].finditer(told.replace(flat(quote), " "))) if kind in _US_SAID else []
        # "The dissent warns of kites. The Court held: ..." names the dissent, and gives its words to the Court.
        court = list(_US_COURT_SAID.finditer(before))
        near = [m for m in _US_SAID[kind].finditer(before)] if kind in _US_SAID else []
        if speaker and not (court and (not near or near[-1].start() < court[-1].start()) and not _US_SAID[kind].search(told[len(before) + len(flat(quote)) :][:120])):
            return ""
        found = found or (named.string.strip().removeprefix("## ").removesuffix(": footnotes") if named else "no heading that names a speaker")
    return f"these words stand under \"{found[:110]}\", so they are not, or not certainly, those of the Court: say in the answer whose they are: {cut(quote)}" if found else ""


def _of_irish(lines: list[str], places: list[int], quote: str, told: str) -> str:
    """`of_speaker` for the judgments that `ie_courts` saved: a heading inside a dissent, such as "Discussion", does not make its words those of the court."""
    for line in places:
        named = next((m for x in reversed(lines[: line + 1]) if (m := _IRISH.match(x))), None)
        if named is None:
            return ""
        one = named["how"].startswith("Judgment")
        judges = [name for name in re.findall(r"[^\W\d_][\w'’-]{2,}", named["who"].partition(", [")[0]) if name[0].isupper() and not name.isupper()]
        if (_IRISH_ONE_TOLD if one else _IRISH_TOLD).search(told) or one and any(re.search(rf"\b{re.escape(flat(name))}\b", flat(told), re.I) for name in judges):
            return ""
    return f"these words stand under \"{named['how']}, {named['who']}\", so they may not be the court's own: say in the answer whose they are: {cut(quote)}"


def _eu_paragraph(lines: list[str], body: str, line: int) -> str:
    """The numbered paragraph of this line in one piece. Without numbers only the line, since nothing tells where the paragraph begins."""
    numbered = numbering(body)
    if not numbered.at(line):
        return flat(lines[line])
    top = next((n for n in range(line, -1, -1) if numbered.begins(n)), line)
    end = next((n for n in range(line + 1, len(lines)) if numbered.begins(n)), numbered.end)
    return flat("\n".join(lines[top:end]))


def _eu_speaker(lines: list[str], body: str, line: int, quote: str) -> tuple[str, str]:
    """("asked" or "argued", what the judgment gives here) for words that are not the Court's own, ("", "") for the others."""
    if any(_EU_REPORT.match(x) for x in lines[:12]):
        return "argued", "this file is the Report for the Hearing, which tells the facts and what the parties say. It is not the judgment"
    numbered = numbering(body)
    # The questions, up to the next numbered paragraph or heading.
    for n in range(line - 1, -1, -1):
        if numbered.begins(n + 1) or len(lines[n]) < 200 and (_EU_COURT.match(lines[n]) or _EU_JUDGMENT.match(lines[n])):
            break
        if re.search(r":\W*$", lines[n][-20:]) and _EU_OPENS.match(flat(lines[n][-600:])):  # a line of any length must not stall the check
            if not numbered.at(line):
                return "asked", "the questions of the national court begin above these words, and the text does not mark where they end"
            return "asked", "these words stand in a question that the national court asked, and not in the answer of the Court"
    text, words = _eu_paragraph(lines, body, line), next((part for x in re.split(r"\[(?:\.\.\.|…)\]", quote) if (part := flat(x))), flat(quote))
    head, found, rest = text.partition(words)
    before = re.split(rf"(?<=[^\W\d_]{{3}}){_SHORT}[.;] (?=[A-ZÀ-Ý¿])", head + words[:1])[-1][:-1][-1000:] if found else ""
    sentence_end = re.search(r"\?|[.;:](?= |$)", (words[-1:] if words[-1:] == "?" else "") + rest)
    if found and sentence_end and sentence_end[0] == "?":
        return "asked", "these words are a question, and not the answer of the Court"
    if (asks := _EU_WHETHER.search(before)) and not _EU_TURN.search(before, asks.end()):
        return "asked", "the Court only repeats here what the national court asks, and answers it further on"
    heads = [(n, by) for n in range(line, -1, -1) if len(lines[n]) < 200 and not re.search(r"[a-z]{3}\.$", lines[n]) for by, form in (("argued", _EU_PARTY), ("facts", _EU_FACTS), ("court", _EU_COURT)) if form.match(lines[n])][:1]
    if heads and heads[0][1] == "facts" and _EU_VIEW.search(before):
        return "asked", "the judgment gives here what the national court says, and not the view of the Court"
    if heads and heads[0][1] == "argued":
        at = heads[0][0]
        name = lines[at].strip()[:60]
        # A heading that is not known, between the arguments and these words, can be where the Court speaks again.
        between = next((lines[n].strip() for n in range(at + 1, line) if numbered.begins(n + 1) and re.match(r"[^\W\d_a-zß-öø-ÿ]", lines[n]) and len(lines[n]) < 160 and not re.search(r"[.:;,)»”’'\"]\s*$", lines[n])), "")
        if between:
            return "argued", f"\"{name}\" stands above these words, and after it \"{between[:60]}\". The text does not mark whether the Court or a party speaks there"
        return "argued", f"these words stand under \"{name}\", so they are not the Court's own"
    return "", ""


def _of_eu(lines: list[str], body: str, places: list[int], quote: str, paragraph: str) -> str:
    """`of_speaker` for a judgment of the EU courts: a question of the national court, or an argument of a party, that the answer gives as what the Court held."""
    said = [_eu_speaker(lines, body, line, quote) for line in places]
    if any(not who for who, _ in said):
        return ""
    who, what = said[0]
    before, _, after = flat(paragraph).partition(flat(quote)[:40])
    after = re.split(r"[.!?][\"')\]]* (?=[^\W\d_a-zß-öø-ÿ])", after[max(0, len(flat(quote)) - 40) :])[0]
    clear, weak = _EU_ASKED if who == "asked" else _EU_ARGUED
    if (_EU_WHETHER.search(quote) or _EU_VIEW.search(quote)) if who == "asked" else clear.search(quote):  # the quotation itself says whose words they are
        return ""
    held = [m.end() for m in _EU_HELD.finditer(before)]
    told = [m.end() for m in clear.finditer(before)]
    if clear.search(after) or told and (not held or told[-1] > held[-1]) or not held and (weak.search(before) or weak.search(after)):
        return ""
    return f"{what}: say in the answer whose words they are, or quote what the Court held: {cut(quote)}"


def of_speaker(body: str, places: list[int], quote: str, paragraph: str, *, eu_court: bool = False) -> str:
    """Whether words from a judgment are only those of a party, of a court below or of a dissent, and the answer does not say so.

    eu_court: a judgment of the EU courts in English, Spanish or French."""
    if eu_court:
        return _of_eu(body.splitlines(), body, places, quote, paragraph) if places else ""
    whole, told = body.splitlines(), paragraph.replace(quote, " ")  # a speaker named inside the quotation is not named by the answer
    if places and (parts := {n: part for n, line in enumerate(whole) if (part := _US_PART.match(line))}):
        return _of_us(parts, places, quote, told)
    if places and _US_COURT_PART.search(body):
        return _of_us_court(whole, places, quote, paragraph)
    if places and any(_IRISH.match(line) for line in whole) and (doubt := _of_irish(whole, places, quote, told)):
        return doubt
    if places and (named := _DUTCH.search(body)):
        return _of_dutch(whole, named, places, quote, told)
    if places and (french := {n: m["part"] for n, line in enumerate(whole) if (m := _PART_FR.match(line))}):
        return _of_french_courts(whole, french, places, quote, told)
    if places and (reasons := next((n for n, line in enumerate(whole) if _REASONS_FR.match(line)), None)) is not None:
        return _of_french(whole, reasons, places, quote, told)
    lines, under = [line if len(line) < 120 and not re.search(r"[a-z]{3}\.$", line) else "" for line in whole], ""  # headings only
    for line in places:
        under = next((above for above in reversed(lines[: line + 1]) if _by_court(above) or _by_party(above) or _IRISH.match(above)), "")
        if not _by_party(under):
            if _GERMAN.search(body) and all(_reported(whole, n, quote) for n in places) and not _SAID_BY.search(told) and not _NAMED.search(told):
                return f"the judgment seems to report here what a party or the court below said, and not its own view: {cut(quote)}"
            return ""
    return f"these words stand under \"{under.strip()[:60]}\", so they may not be the court's own: {cut(quote)}" if under and not _SAID_BY.search(told) and not (_BELOW.match(under) and _BELOW_NAMED.search(told)) and not (_ADVICE.match(under) and _ADVICE_TOLD.search(told)) else ""


# What a US document is, and the words of an answer that say so (`us_docs`).
_NOT_THE_RULE = {"summary", "preamble", "contact", "appendix"}
_PREAMBLE_TOLD = re.compile(r"\b(?:preamble|supplementary information|summary|explan\w+|explain\w*|commentary)\b", re.I)
_PUBLISHED = {
    "proposed rule": (re.compile(r"\bpropos\w+", re.I), "from a proposed rule, which is not law"),
    "notice": (re.compile(r"\b(?:notices?|guidance|statement|announce\w*)\b", re.I), "from a notice, which is not a rule"),
}


def of_publication(record: dict[str, Any], body: str, places: list[int], quote: str, paragraph: str) -> str:
    """Whether words from a document of the Federal Register are no rule, or no longer count, and the answer does not say so."""
    told, kind = paragraph.replace(quote, " "), record["publication"]
    if (revoked := record.get("revoked")) and not re.search(r"\b(?:revo[kc]\w+|rescind\w*|supersed\w+|no longer|repeal\w*)\b", told, re.I):
        return f"this order was ended since ({revoked[:200]}), and the answer does not say so: {cut(quote)}"
    if kind in _PUBLISHED and not _PUBLISHED[kind][0].search(told):
        return f"these words are {_PUBLISHED[kind][1]}: say so in the answer: {cut(quote)}"
    parts = passages.read(body)
    if places and all(passages.at(parts, line).provision in _NOT_THE_RULE for line in places) and not _PREAMBLE_TOLD.search(told):
        return f"these words stand in the part where the agency explains its document (summary or preamble), not in the text of the rule: say so, or quote the rule: {cut(quote)}"
    return ""


def _without_verb(text: str) -> str:
    """The text with "can" for each "may" that stands behind a number and is no month."""
    return _MAY.sub(lambda m: f"{m[1] or m[2]}can", text)


def of_dates(answer: str, events: dict[str, str]) -> list[str]:
    """Weekdays that do not fit; facts of the opening with another date than the case; an opening whose dates the reasoning never comes back to."""
    text = _without_verb(LINK.sub(r"\1", answer).replace("*", ""))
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
    out += _of_slash_dates(text, opening, events)
    known = {(int(d[6:]), int(d[4:6])) for d in events.values()}
    first, later = ({(int(d), MONTHS[m.lower()]) for _, d, m, _ in _DAY.findall(part)} - known for part in (opening, reasons))
    if first and later and not first & later:
        out.append(f"no date of the opening ({', '.join(f'{d}/{m}' for d, m in sorted(first))}) comes back in the reasoning: check which one is right")
    return out


def _of_slash_dates(text: str, opening: str, events: dict[str, str]) -> list[str]:
    """Facts given in numbers, as 9/10/2026: another date than the case has, or one that is the date of the case in one reading only."""
    out = []
    for name, day in events.items():
        said = re.search(rf"(?<!of the )(?<!de la )(?<!del )\b{re.sub('[-_]+', '[-_ ]', name)}\b(?:\s+[^\W\d]+){{0,3}}:?\s+(\d{{1,2}}/\d{{1,2}}/\d{{4}})\b", without_quotations(opening), re.I)
        if said and not re.search(r"\b(?:after|before|until|since|desde|hasta|antes|después|despues)\b", said[0], re.I) and (can := _readings(said[1])) and day not in can:
            out.append(f"the answer says \"{said[0]}\", but {name} is {_iso_date(day)} in the case file")
    for token, can in _two_readings(without_quotations(_ACT_DATE.sub(" ", text))).items():
        names = [name for name, day in events.items() if day in can]
        if names and not set(can) <= set(events.values()):
            out.append(f"{_both(token, can)}. In the case file {names[0]} is {_iso_date(events[names[0]])}")
    return out


_ABBR_MONTHS: dict[str, int] = {
    **MONTHS,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
    "ene": 1, "abr": 4, "ago": 8, "dic": 12, "janv": 1, "févr": 2, "fevr": 2, "avr": 4, "juil": 7, "déc": 12,
}
_MONTH_ALT = "|".join(sorted(_ABBR_MONTHS, key=len, reverse=True))
_WEEKDAY_ALT = "|".join(sorted(_WEEKDAYS, key=len, reverse=True))
_OPT_WEEKDAY = rf"(?:(?:{_WEEKDAY_ALT}),?\s+)?"
_DMY_WORD = rf"(?:(?:the |el |le )?\d{{1,2}}(?:st|nd|rd|th|er|º)?\s+(?:(?:of|de)\s+)?(?:{_MONTH_ALT})\.?(?:{_OF_YEAR}\d{{4}})?)"
_MDY_WORD = rf"(?:(?:{_MONTH_ALT})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:{_OF_YEAR}\d{{4}})?)"
_ISO_STR = r"\d{4}-\d\d-\d\d"
_SLASH_STR = r"\d{1,2}[/.]\d{1,2}[/.]\d{4}"
_DATE_TOKEN = rf"(?:{_ISO_STR}|{_SLASH_STR}|{_DMY_WORD}|{_MDY_WORD})"
_NAMED_DAY = rf"(?:{_ISO_STR}|{_DMY_WORD}|{_MDY_WORD})"
_ANY_DATE_RE = re.compile(rf"\b{_DATE_TOKEN}\b", re.I)
_DMY_RE = re.compile(rf"\b(?:the |el |le )?(\d{{1,2}})(?:st|nd|rd|th|er|º)?\s+(?:(?:of|de)\s+)?({_MONTH_ALT})\.?(?:{_OF_YEAR}(\d{{4}}))?\b", re.I)
_MDY_RE = re.compile(rf"\b({_MONTH_ALT})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:{_OF_YEAR}(\d{{4}}))?\b", re.I)
_SLASH_RE = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b")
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
# "You must act no later than 9 September": what the reader has to do, with any verb, or what must be filed, and the last day for it.
# Not "before", because "act before 8 September" is right when the last day is the 7th, nor "until", which also tells how long to go on with something.
# What somebody else has to do ("the seller must refund you by ...", "the refund must be made by ...") can have another time limit, and is only
# shown as another date. So words that can be theirs as well, such as "sent", need a subject that is the reader's, and in Spanish "debe" none.
_YOU_HAVE_TO = (
    r"(?:\byou\s+(?:must|should|have\s+to|need\s+to)\b(?!\s+not\b)|\bmust\s+be\s+(?:filed|lodged|submitted|exercised)\b"
    r"|\b(?:appeal|claim|notice|complaint|application|request|withdrawal|objection|form|letter)\s+must\s+be\s+(?:sent|made|brought|received|given)\b"
    r"|\b(?:debes|deber[aá]s|tienes\s+que|usted\s+(?:debe|deber[aá]|tiene\s+que))\b|\bdeb(?:e|er[aá])\s+ser\s+(?:presentad|interpuest|enviad|ejercid)[oa]\b"
    r"|(?<![\w,)”»\"] )\bdeb(?:e|er[aá])\s+[^\W\d_]+[aei]r(?:l[aeo]s?)?\b|\b(?:consumidora?|compradora?|interesad[oa]|recurrente)\s+deb(?:e|er[aá])\b"
    r"|\bvous\s+dev(?:ez|rez)\b(?!\s+pas\b)|\bdoi(?:t|vent)\s+[eê]tre\s+(?:d[eé]pos|introdui|form|pr[eé]sent|envoy|exerc)\w*)"
)
# "You have until 9 September", "you can withdraw up to 9 September": the reader's own last day, with no duty in it. After "can", only what has
# a last day by law, because "you can keep using it until 9 September" has none. "The seller has until ..." is somebody else's.
_YOU_CAN_UNTIL = (
    r"(?:\b(?:you|the\s+(?:consumer|buyer|tenant|appellant|applicant))\s+(?:still\s+|only\s+)?(?:have|has|had)\s+(?:only\s+|time\s+)?(?:until|up\s+to|till)"
    r"|\byou\s+(?:can|may|could)\s+(?:still\s+|only\s+)?(?:withdraw|appeal|cancel|claim|complain|object|file|lodge|submit|apply|sue)\b(?:(?!\b(?:and|but|or|if|as\s+the)\b)[^.,;\n]){0,60}?"
    r"\b(?:until|till|up\s+to|by|no\s+later\s+than|on\s+or\s+before)(?:\s+and\s+including)?"
    r"|(?<!\bno )\b(?:tienes|dispones|usted\s+(?:tiene|dispone)|(?:consumidora?|compradora?|interesad[oa]|recurrente)\s+(?:tiene|dispone))\s+(?:de\s+)?(?:plazo\s+|tiempo\s+)?hasta\s+el"
    r"|(?<!\bno )\b(?:puedes|usted\s+puede|(?:consumidora?|compradora?|interesad[oa]|recurrente)\s+puede)\s+(?:desistir|recurrir|reclamar|apelar|impugnar|demandar|presentar|interponer|ejercer)\b(?:(?!\b(?:y|pero|o|si)\b)[^.,;\n]){0,60}?\bhasta\s+el"
    r"|\bvous\s+(?:avez|disposez)\s+jusqu['’]au|\bvous\s+pouvez\s+(?:vous\s+r[eé]tracter|faire\s+appel|contester|r[eé]clamer)\b[^.,;\n]{0,60}?\bjusqu['’]au)"
)
# Between the two, nobody else may begin to have a duty: "You must send it back, and the seller must refund you by ...".
_SAME_DUTY = r"(?:(?!\b(?:must|shall|will|has\s+to|have\s+to|debe|deber[aá]|doit|devra|desde|as\s+the)\b)[^.;\n])"
_NOT_AFTER = r"(?:no\s+later\s+than|not\s+later\s+than|at\s+the\s+latest\s+(?:on|by)|on\s+or\s+before|a\s+m[aá]s\s+tardar\s+el|como\s+(?:muy\s+tarde|m[aá]ximo)\s+el|au\s+plus\s+tard\s+le)"
_STRONG_DEADLINE_AFTER = re.compile(
    rf"\b(?:deadlines?|last day|final day|time limits?|plazos?|vencimientos?|último día|ultimo dia|d[eé]lais?|date limite)\s*(?:of|:)\s*{_OPT_WEEKDAY}({_DATE_TOKEN})\b"
    rf"|\b(?:deadlines?|last day|final day|time limits?|withdrawal\s+period|appeal\s+period|limitation\s+period|grace\s+period|right\s+to\s+(?:withdraw|appeal|claim|file)|plazos?|vencimientos?|último día|ultimo dia|d[eé]lais?|date limite)\b"
    rf"{_NO_START_CROSS}{{0,45}}?"
    rf"\b(?:(?:is|was|are|were|will\s+be|es|ser[aá]){_OPT_ADV}(?:\s+el)?|ends?(?:\s+on)?|ended(?:\s+on)?|expires?(?:\s+at\s+\w+)?(?:\s+on)?|expired(?:\s+on)?|lapses?(?:\s+on)?|falls?\s+on|passed\s+on|would\s+be|runs?\s+(?:to|until)|on\s+or\s+before|no\s+later\s+than|before|until|(?:termin|finaliz|acab|expir)(?:a|[oó]|ar[aá])(?:\s+el)?|venc(?:e|i[oó]|er[aá])(?:\s+el)?|est(?:\s+le)?|al|hasta(?:\s+el)?|au|jusqu['’]au)\s+"
    rf"{_OPT_WEEKDAY}({_DATE_TOKEN})\b"
    rf"|\b(?:expires?|expired|lapses?)\s+(?:(?:at\s+\w+\s+)?on\s+)?{_OPT_WEEKDAY}({_DATE_TOKEN})\b"
    rf"|\b(?:must\s+(?:file|submit|send|appeal|respond|withdraw)|(?:file|submit|send)\s+(?:the\s+|your\s+)?(?:notice|claim|appeal|application|withdrawal|form))\s+"
    rf"(?:on\s+or\s+before|no\s+later\s+than|by|before|until)\s+{_OPT_WEEKDAY}({_DATE_TOKEN})\b"
    rf"|{_YOU_HAVE_TO}(?:{_SAME_DUTY}{{0,120}}?\b{_NOT_AFTER}|{_SAME_DUTY}{{0,40}}?\bby)\s+{_OPT_WEEKDAY}({_DATE_TOKEN})\b"
    rf"|\byou\s+(?:must|should)\s+not\b{_SAME_DUTY}{{0,80}}?\blater\s+than\s+{_OPT_WEEKDAY}({_DATE_TOKEN})\b"
    rf"|{_YOU_CAN_UNTIL}\s+{_OPT_WEEKDAY}({_DATE_TOKEN})\b",
    re.I,
)
_STRONG_DEADLINE_BEFORE = re.compile(
    rf"\b({_DATE_TOKEN})\b[^.;\n]{{0,25}}?\b(?:is|was)\s+(?:the\s+)?(?:last|final)\s+day\b"
    rf"|\b({_DATE_TOKEN})\b[^.;\n]{{0,15}}?\b(?:is|was)\s+(?:the|your)\s+deadline\b",
    re.I,
)
# Three sentences that the pattern above takes for a claim about the last day, although they say something else. What they say is checked instead.
# "The deadline expired before 10 September": true when the last day is earlier. "had not expired before" says the opposite, and stays a claim.
_OVER_BEFORE = re.compile(rf"\b(?:expired|ended|lapsed|passed)\s+before\s+{_OPT_WEEKDAY}{_DATE_TOKEN}$", re.I)
_NEGATED = re.compile(r"\b(?:not?|never|nor|neither|without|hardly)\b|n['’]t\b", re.I)
# "because your notice was 1 September": the day of the notice.
_BECAUSE_NOTICE = re.compile(
    rf"\bbecause\s+(?:(?:your|the|their|his|her|our|my|its)\s+)?(?:notice|letter|appeal|application|claim|complaint|withdrawal|request|e-?mail|form|submission)\s+was\s+{_OPT_WEEKDAY}{_DATE_TOKEN}\b", re.I
)
# "The first day of the withdrawal period is 25 August": true when the calculation starts counting there.
_FIRST_DAY = re.compile(
    rf"\b(?:first\s+day\s+of\s+(?:(?:the|your|this|that)\s+)?(?:[\w-]+\s+){{0,3}}?(?:period|deadline|time\s+limit)\s+(?:is|was)|primer\s+d[ií]a\s+del\s+plazo(?:\s+[\w-]+){{0,3}}?\s+(?:es|fue)(?:\s+el)?|premier\s+jour\s+du\s+d[eé]lai(?:\s+[\w-]+){{0,3}}?\s+est(?:\s+le)?)\s+"
    rf"{_OPT_WEEKDAY}({_DATE_TOKEN})\b",
    re.I,
)
# "The deadline is five days before 15 June": the day from which one counts back, no last day.
_COUNTED_BACK = re.compile(rf"\b(?:days?|months?|years?)\s+before\s+(?:the\s+[\w-]+\s+(?:of|on)\s+)?{_OPT_WEEKDAY}({_DATE_TOKEN})\b", re.I)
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


def _readings(token: str) -> tuple[str, ...]:
    """The days that a date in numbers can mean: with the day first, then with the month first. Between points, as 9.10.2026, the day always comes first."""
    if not (m := _SLASH_RE.fullmatch(token)):
        return ()
    one, two, year = int(m[1]), int(m[2]), int(m[3])
    out = []
    for day, month in ((one, two), (two, one)):  # 9/25/2026 can only have the month first
        try:
            out.append(date(year, month, day).strftime("%Y%m%d"))
        except ValueError:
            continue
    return tuple(dict.fromkeys(out[:1] if "/" not in token else out))


# The same day in words or as YYYY-MM-DD right beside a date in numbers, "9 October 2026 (9/10/2026)", tells which one is meant.
_SAME_DAY = r"\s*(?:[(\[=]|,?\s*(?:i\.?e|that is|es decir|o sea|c['’]est-à-dire|soit)\b\.?)[\s,(:]*"


def _slash_days(text: str) -> dict[str, tuple[str, ...]]:
    """Dates in numbers that can mean two different days, as written, with both; with one when its weekday, or the same day in words beside it, tells which is meant."""
    out: dict[str, set[str]] = {}
    for m in _SLASH_RE.finditer(text):
        if len(can := _readings(m[0])) < 2:
            continue
        near = [found[1] for found in (re.search(rf"({_NAMED_DAY}){_SAME_DAY}$", text[max(0, m.start() - 60) : m.start()], re.I), re.match(rf"{_SAME_DAY}({_NAMED_DAY})", text[m.end() : m.end() + 60], re.I)) if found]
        weekday = re.search(rf"\b({_WEEKDAY_ALT}),?\s+(?:the |el |le )?$", text[max(0, m.start() - 20) : m.start()], re.I)
        told = {day for x in near if (day := _parse_date_token(x)) in can} or {d for d in can if weekday and _WEEKDAYS[weekday[1].lower()] == date(int(d[:4]), int(d[4:6]), int(d[6:])).weekday()}
        out.setdefault(m[0], set()).update(told)
    return {token: tuple(told) if len(told) == 1 else _readings(token) for token, told in out.items()}


def _two_readings(text: str) -> dict[str, tuple[str, ...]]:
    return {token: can for token, can in _slash_days(text).items() if len(can) > 1}


def _both(token: str, can: tuple[str, ...]) -> str:
    return f"{token} can be {' or '.join(f'{_iso_date(d)} ({how} first)' for d, how in zip(can, ('day', 'month')))}: write it as YYYY-MM-DD, or with the name of the month"


def _parse_date_token(token: str, default_years: set[int] | None = None, prefer_dates: set[str] | None = None) -> str | None:
    tok = token.strip()
    if m := re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", tok):
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).strftime("%Y%m%d")
        except ValueError:
            return None
    if m := _SLASH_RE.fullmatch(tok):
        return next(iter(_readings(tok)), None)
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


def _no_such_day(token: str, default_years: set[int] | None) -> bool:
    """Whether a written date is on no calendar: 31 September, or 29 February when none of the years of the case has one."""
    if m := re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", token):
        years, month, day = {int(m[1])}, int(m[2]), int(m[3])
    elif m := _SLASH_RE.fullmatch(token):
        if _readings(token):
            return False
        month, day = sorted((int(m[1]), int(m[2])))  # neither order gives a day: the larger number is no month
        years = {int(m[3])}
    elif m := _DMY_RE.fullmatch(token) or _MDY_RE.fullmatch(token):
        number, name = (m[1], m[2]) if m[1].isdigit() else (m[2], m[1])
        years, month, day = {int(m[3])} if m[3] else default_years or {2024}, _ABBR_MONTHS[name.lower()], int(number)
    else:
        return False
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return False  # another number, such as "over 65 may apply"
    for year in years:
        try:
            date(year, month, day)
            return False
        except ValueError:
            continue
    return True


class _Prose(NamedTuple):
    """The dates in the words of an answer itself, without its quotations, as YYYYMMDD."""

    found: set[str]  # all of them
    strong: set[str]  # given as the last day
    weak: set[str]  # near words such as "until"
    over: set[str]  # the deadline is said to have ended before them
    firsts: set[str]  # given as the first day of the period
    impossible: list[str]  # as written: days that no calendar has
    impossible_deadline: bool  # one of those is given as the last day
    unclear: dict[str, tuple[str, ...]]  # as written: dates in numbers with two readings. Both stand in the sets above

    def shown(self, dates: Iterable[str]) -> str:
        """These days for a message, one with two readings as it was written."""
        written = {d: _both(token, can) for token, can in self.unclear.items() for d in can}
        return ", ".join(dict.fromkeys(written.get(d) or _iso_date(d) for d in sorted(dates)))


def _dates_in_prose(
    text: str,
    *,
    default_years: set[int] | None = None,
    prefer_dates: set[str] | None = None,
) -> _Prose:
    clean = _without_verb(_ACT_DATE.sub(" ", without_quotations(text)))
    slashed = _slash_days(clean)

    def parse(token: str) -> set[str]:
        """Every day the token can mean, so that a wrong one is never passed for a right one."""
        return set(slashed.get(token.strip()) or filter(None, [_parse_date_token(token, default_years, prefer_dates)]))

    impossible = list(dict.fromkeys(m[0].strip() for m in _ANY_DATE_RE.finditer(clean) if _no_such_day(m[0].strip(), default_years)))
    found = set(dates_in(clean)) | {d for m in _ANY_DATE_RE.finditer(clean) for d in parse(m[0])}
    firsts = {d for m in _FIRST_DAY.finditer(clean) for d in parse(m[1])}
    # Without these clauses a claim that goes on behind them is still read: "The deadline, because the notice was 1 September, is 9 October".
    claims = _BECAUSE_NOTICE.sub(" ", _FIRST_DAY.sub(lambda m: " " if parse(m[1]) else m[0], clean))
    strong: set[str] = set()
    over: set[str] = set()
    no_deadline = False
    for pattern in (_STRONG_DEADLINE_AFTER, _STRONG_DEADLINE_BEFORE):
        for m in pattern.finditer(claims):
            token = next(filter(None, m.groups()), "")
            if parsed := parse(token):
                before = _OVER_BEFORE.search(m[0]) and not _NEGATED.search(claims[max(0, m.start() - 25) : m.end()])
                (over if before else strong).update(parsed)
            else:
                no_deadline |= _no_such_day(token.strip(), default_years)
    weak = {d for m in _WEAK_DEADLINE_AFTER.finditer(clean) for d in parse(m[1])}
    return _Prose(found, strong, weak, over, firsts, impossible, no_deadline, {token: can for token, can in slashed.items() if len(can) > 1})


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
    def no_day(place: str, prose: _Prose, linked: bool = False) -> None:
        """Tells of a date that no calendar has. As the last day beside a calculation it is a contradiction."""
        said = f"{place} gives a date that does not exist ({', '.join(prose.impossible)})"
        if linked and prose.impossible_deadline:
            problems.append((place, f"{said} as the deadline"))
        elif prose.impossible:
            warnings.append(f"{said}: check the day, the month and the year")

    def two_readings(place: str, prose: _Prose, right: set[str], told: list[str]) -> None:
        """Tells of a date in numbers that is right in one reading at most, unless a message for this place shows it already."""
        for token, can in prose.unclear.items():
            if not set(can) <= right and not set(can) & event_dates and not any(token in message for message in told):  # `of_dates` tells of one that can be a date of the case
                warnings.append(f"{place}: {_both(token, can)}")

    for number, unit in enumerate(units, 1):
        text = LINK.sub(r"\1", unit.text).replace("*", "")
        before = len(problems), len(warnings)
        linked_deadlines = [deadline_records[lk["path"]] for lk in unit.links if lk["path"] in deadline_records]
        if linked_deadlines:
            targets: set[str] = set()
            context_dates = set(event_dates)
            rec_dates: set[str] = set()
            first_days: set[str] = set()  # the first day that each calculation counts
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
                    if rec.get("before"):
                        text = _COUNTED_BACK.sub(lambda m: " " if _parse_date_token(m[1], _years_of({s_str})) == s_str else m[0], text)  # noqa: B023
                    if rec.get("start_inclusive"):
                        first_days.add(s_str)
                    else:
                        try:
                            first_days.add((date.fromisoformat(str(s)) + timedelta(days=-1 if rec.get("before") else 1)).strftime("%Y%m%d"))
                        except ValueError:
                            pass
                    context_dates |= first_days
                for h in rec.get("holidays") or []:
                    context_dates.add(str(h).replace("-", ""))
            prose = _dates_in_prose(text, default_years=_years_of(rec_dates) or global_years, prefer_dates=context_dates)
            claimed, strong, weak = prose[:3]
            if _DEADLINE_CUE.search(text) or prose.impossible_deadline:
                no_day(f"paragraph {number}", prose, linked=True)
            if not claimed:
                continue
            # Explicit deadline assertions must match `deadline` or `grace_day` ONLY (never a start date, holiday, or other event).
            bad = sorted((strong - targets) | {d for d in prose.over if not targets or d <= max(targets)} | (prose.firsts - first_days))
            expected = ", ".join(sorted({str(rec.get("deadline")) for rec in linked_deadlines if rec.get("deadline")}))
            halves = {token: can for token, can in prose.unclear.items() if set(can) & set(bad) and not set(can) <= set(bad)}
            for token, can in halves.items():  # right in one reading only
                problems.append((f"paragraph {number}", f"{_both(token, can)}. Only one of them agrees with the linked `fazan deadline` calculation ({expected})"))
            bad = [d for d in bad if not any(d in can for can in halves.values())]
            if bad:
                problems.append(
                    (f"paragraph {number}", f"deadline date ({prose.shown(bad)}) does not match the linked `fazan deadline` calculation ({expected})")
                )
            elif not halves:
                # In a linked deadline paragraph whose prose mentions a deadline/period cue (or weak cue), warn on ANY unexplained date outside context_dates so no wrong deadline passes silently.
                unquoted = without_quotations(text)
                extra_dates = (claimed - context_dates) if (_DEADLINE_CUE.search(unquoted) or _PERIOD_WORD_RE.search(unquoted)) else (weak - context_dates)
                odd = sorted(extra_dates - {d for can in prose.unclear.values() if set(can) & event_dates for d in can})  # `of_dates` tells of those
                if odd:
                    warnings.append(
                        f"paragraph {number} mentions another date ({prose.shown(odd)}) alongside `fazan deadline` ({expected}): check that it does not contradict the calculated deadline"
                    )
            if _DEADLINE_CUE.search(text):
                two_readings(f"paragraph {number}", prose, context_dates, [x for _, x in problems[before[0] :]] + warnings[before[1] :])
            continue
        prose = _dates_in_prose(text, default_years=global_years, prefer_dates=known_all_dates)
        claimed, asserted = prose.found, prose.strong | prose.weak | prose.over | prose.firsts
        if _DEADLINE_CUE.search(text):
            no_day(f"paragraph {number}", prose)
        if not claimed:
            continue
        if _DEADLINE_CUE.search(text) and _PERIOD_CUE.search(text) and not (claimed & known_last_days):
            warnings.append(f"paragraph {number} appears to calculate a deadline ({prose.shown(claimed)}) without citing `fazan deadline`: {hint}")
        elif known_last_days and _DEADLINE_CUE.search(text):
            off = sorted((asserted - known_last_days - event_dates) | {d for d in (claimed - known_last_days - event_dates) if not min_start or d > min_start})
            if off and not (claimed & known_last_days):
                warnings.append(
                    f"paragraph {number} states a deadline date ({prose.shown(off)}) that does not match any cited `fazan deadline` calculation ({', '.join(_iso_date(d) for d in sorted(known_last_days))})"
                )
        if _DEADLINE_CUE.search(text):
            two_readings(f"paragraph {number}", prose, known_all_dates, warnings[before[1] :])
    for text in bare:
        clean = text.replace("*", "")
        prose = _dates_in_prose(clean, default_years=global_years, prefer_dates=known_all_dates)
        claimed, asserted = prose.found, prose.strong | prose.weak | prose.over | prose.firsts
        if _DEADLINE_CUE.search(clean):
            no_day("an unquoted paragraph", prose)
        if not claimed or not _DEADLINE_CUE.search(clean):
            continue
        if _PERIOD_CUE.search(clean) and not (claimed & known_last_days):
            warnings.append(f"unquoted deadline claim ({prose.shown(claimed)}) has no `fazan deadline` citation: {hint}")
        elif known_last_days:
            off = sorted((asserted - known_last_days - event_dates) | {d for d in (claimed - known_last_days - event_dates) if not min_start or d > min_start})
            if off and not (claimed & known_last_days):
                warnings.append(
                    f"unquoted deadline claim ({prose.shown(off)}) does not match any cited `fazan deadline` calculation ({', '.join(_iso_date(d) for d in sorted(known_last_days))})"
                )
        elif asserted - event_dates:
            warnings.append(f"unquoted deadline claim ({prose.shown(asserted - event_dates)}) has no `fazan deadline` citation: {hint}")
        two_readings("an unquoted paragraph", prose, known_all_dates, [x for _, x in problems] + warnings)
    return problems, warnings
