# Which countries and bodies Fazan covers, and what is missing

Each name leads to the official site. Checked on 26 December 2026 by asking the official sources a few slow questions, without a key. "Tested" means that a request was sent and the answer read.

## How a source is judged

- **Compare by date:** the official source gives the wording of a provision on a past date, so `fazan compare` can set the dates of a case side by side.
- **Find and read:** a law or decision can be found and saved, without its earlier wordings. A court decision has one text and one date, so this is the most a court can have.
- **Address only:** `fazan sources find` names the official site. The agent opens it in a browser that the user sees, or the user does.
- **Not possible:** the terms forbid it, a human check stands in front, the site refuses the connection, or it wants a key that nobody has given.

A `robots.txt` alone does not close a source. It is written for crawlers, and Fazan asks one question for one person. Its pace is kept. Several sources first put down as closed for that reason were opened again and tested: the Dutch search, the German and Polish court decisions, the US regulations by day, and the laws of Belgium, Latvia and Lithuania.

## What the code covered before this work

| Whose law | Level | Command |
|---|---|---|
| [Spain](https://www.boe.es/) (state law, and regional acts that the BOE consolidates) | compare by date | `fazan law boe` |
| [European Union](https://eur-lex.europa.eu/) | compare by date | `fazan law eu` |
| [United Kingdom](https://www.legislation.gov.uk/) | compare by date | `fazan law uk` |
| [Spanish Constitutional Court](https://hj.tribunalconstitucional.es/), [Catalan gazette](https://portaljuridic.gencat.cat/), [Spanish data protection agency](https://www.aepd.es/) | find and read | `fazan law es` |
| [Court of Justice of the EU](https://infocuria.curia.europa.eu/), [European Parliament](https://data.europarl.europa.eu/), [Commission infringement cases](https://ec.europa.eu/implementing-eu-law/search-infringement-decisions/) | find and read | `fazan law eu` |
| [European Court of Human Rights](https://hudoc.echr.coe.int/), its [executed judgments](https://hudoc.exec.coe.int/), [anti-torture committee](https://hudoc.cpt.coe.int/), [Social Charter](https://hudoc.esc.coe.int/) | find and read | `fazan law hudoc` |
| [UN treaty bodies](https://juris.ohchr.org/) | find and read | `fazan law un` |
| Trademark registers of the [EU](https://euipo.europa.eu/eSearch/), [Spain](https://consultas2.oepm.es/LocalizadorWeb/), [France](https://data.inpi.fr/marques/) and the [US](https://tsdr.uspto.gov/) | find and read, with a free key | `fazan law trademark` |
| [Records of US cities and states](https://dev.socrata.com/data/) (portals on Socrata) | find a set, read the rows of one building, case, licence or day; no law | `fazan law us-data` |
| 13 more countries, by a title or number in an [open dataset](https://github.com/legalize-dev) | a lead to the official address | `fazan sources find COUNTRY --law` |

## Countries, ranked by use against effort and permission

| # | Country | Dated wording | Terms | Access | Language | Level it can reach | Effort | Status |
|---|---|---|---|---|---|---|---|---|
| 1 | [Austria (RIS)](https://www.ris.bka.gv.at/) | per section, with begin and end | CC BY 4.0; one request in two seconds | API | German | compare by date | small | built: compare by date |
| 2 | [Italy (Normattiva)](https://www.normattiva.it/) | per article, with begin and end | CC BY 4.0; say that it is not authentic and free | API | Italian | compare by date | medium | built and tested on saved answers; not joined, since the site stopped answering before the live run |
| 3 | [Netherlands (BWB)](https://wetten.overheid.nl/) | per act; begin date on each article | CC0 | XML files, search | Dutch | compare by date | medium | built: compare by date |
| 4 | [Switzerland (Fedlex)](https://www.fedlex.admin.ch/) | per act; readable files from 2021 in the act tested | free, for money only in improved form | SPARQL, XML | German, French, Italian | compare by date from the first readable file | medium | built: compare by date from the first readable file, 2019 to 2021 for most acts |
| 4 | [Liechtenstein (Lilex)](https://www.gesetze.li/) | per act, every version that the site keeps; of older acts often only from about 2008 | not found | HTML without documentation | German | compare by date | medium | built: compare by date, where the site has a version |
| 5 | [US federal regulations (eCFR)](https://www.ecfr.gov/) | per section and day, from about January 2017 | public domain | API | English | compare by date; court rulings are not shown | medium | built: compare by date from 3 January 2017 |
| 5 | [US federal statutes (US Code)](https://uscode.house.gov/) | per section: a yearly edition since 1994, and today's text with its last public law; the history under each section dates every change | public domain | HTML | English | compare by date; court rulings are not shown | medium | built: compare by date from about 1994, earlier where nothing changed since. A day between two changes of one year can be missing |
| 6 | [Belgium (Justel)](https://www.ejustice.just.fgov.be/) | per act: every archived version | free reuse, also commercial; name source and date | HTML | French, Dutch | compare by date | medium | built: compare by date |
| 7 | [Portugal (Diário da República)](https://diariodarepublica.pt/) | per article; its own dates are those of publication, and the tool works out the start | free access for all; reuse not mentioned | JSON without documentation | Portuguese | compare by date | large | built: compare by date |
| 8 | [Luxembourg (Legilux)](https://legilux.public.lu/) | per act, for 1,431 consolidated acts | CC BY | SPARQL, XML | French | compare by date where consolidated | small after Switzerland | built: compare by date |
| 9 | [Canada, federal](https://github.com/justicecanada/laws-lois-xml) | per act, from February 2021 | Open Government Licence | XML that the Justice Department publishes on GitHub | English, French | compare by date from 2021 | medium | built: compare by date from about 2021 |
| 9 | Canadian provinces: [Ontario](https://www.ontario.ca/laws), [British Columbia](https://www.bclaws.gov.bc.ca/), [Manitoba](https://web2.gov.mb.ca/laws/) | Ontario and Manitoba: the whole law per period (Manitoba from about 2009). British Columbia: every change since 6 September 2000, with the words it replaced | copying allowed; the King's Printer Licence; OpenMB | JSON of the page itself; documented XML; HTML | English | compare by date | medium | built: `fazan law ca-on`, `ca-bc`, `ca-mb`. In British Columbia a day stays open when a later change is not printed in full: in five old copies of three acts from the Wayback Machine, 456 sections had the same words and none had others, and 88 were left open |
| 10 | [Australia, federal](https://www.legislation.gov.au/) | per act, from about 1997 in the act tested | CC BY 4.0 | API, ePub | English | compare by date | medium | built: compare by date, where the register has a file |
| 11 | [Finland (Finlex)](https://www.finlex.fi/) | per version, with traps | CC BY 4.0 | API, XML | Finnish, Swedish | compare by date | medium | built: compare by date |
| 12 | [Estonia (Riigi Teataja)](https://www.riigiteataja.ee/) | per act, every version from June 2002 | CC BY-SA 4.0 in the open data portal | JSON search, XML | Estonian | compare by date | small | built: compare by date from June 2002 |
| 13 | [Czechia (e-Sbírka)](https://e-sbirka.gov.cz/) | per act, every version since publication | no rights claimed, like CC0, in the open data record | SPARQL, one JSON file | Czech | compare by date | medium | built: compare by date, also Czechoslovak acts from 1918 |
| 14 | [Slovakia (Slov-Lex)](https://www.slov-lex.sk/) | per act, every version since publication | not found for these pages | HTML, JSON search | Slovak | compare by date | medium | built: compare by date, also Czechoslovak acts from 1945 |
| 15 | [Latvia (Likumi.lv)](https://likumi.lv/) | per act | silent | HTML | Latvian | compare by date | medium | built: compare by date, with the versions the site keeps |
| 16 | [Japan (e-Gov)](https://laws.e-gov.go.jp/) | per act, every version from April 2017 | PDL 1.0, also commercial | API | Japanese | compare by date | medium | built: compare by date from April 2017 |
| 17 | [Hong Kong](https://www.elegislation.gov.hk/) | per section, from 1997 | commercial use allowed; indemnity clause | parts of large zip files; the site itself sends programs to a browser check | English, Chinese | compare by date | medium | built: compare by date; the rules of amending ordinances stay an open point |
| 17 | [Taiwan](https://law.moj.gov.tw/) | per act, the text after each change, by the day of promulgation; the start is in the history of the act | Open Government Data License 1.0 | HTML | Chinese | compare by date | medium | built: compare by date, back to the first text the site keeps (Labour Standards Act: 1984) |
| 17 | [Georgia](https://matsne.gov.ge/) (the country) | per act, every consolidated version, by the day a change was signed; the page of each act gives its start | none found; ten seconds between requests | HTML | Georgian | compare by date | medium | built: compare by date for laws. By-laws: only paid |
| 17 | [Denmark (Retsinformation)](https://www.retsinformation.dk/) | per law, a list of its editions and of the acts between them; no text for each day | [free to use](https://www.retsinformation.dk/static/api.html), also commercially; not to look endorsed | XML and JSON | Danish | compare by date, where the editions and the acts between them prove the words | medium | built: back to about 2009, older editions have no text that a program can read. A day after a change that no edition holds yet is not proven, and the change is printed as its act words it |
| 17 | [Armenia (ARLIS)](https://www.arlis.am/) | per act, every version with its first and last day; a part of a change that starts later is written into the version already there | none found | HTML | Armenian | compare by date | medium | built: compare by date, back to the act as it was made (Labour Code: 2005) |
| - | [Serbia](https://pravno-informacioni-sistem.rs/) | not looked at | its [terms](https://pravno-informacioni-sistem.rs/static/termsOfService) allow copies for personal, non-commercial use only and strictly forbid automated systems, software or processes to extract or store data | pages behind a script | Serbian | none | - | not built: the terms, 28 December 2026. A person may link to its public pages |
| - | [Albania](https://qbz.gov.al/) | addresses for consolidated texts by date (`/eli/.../cons/<time>`), seen in the script of the site only: no such text was opened | none found on 28 December 2026: the site has no page of terms among its pages, and answers its start page for `robots.txt` | pages behind a script; the address its data comes from was not found | Albanian | none | not known | open: one look on 28 December 2026. The most promising of the three here, because of the dated addresses |
| - | [Kosovo](https://gzk.rks-gov.net/) | each act as published, with a list of the later acts that change it; no consolidated text on the page of the one act looked at (Law 03/L-212) | none found; `robots.txt` closes its data service `/gzk.asmx` | HTML | Albanian, Serbian, English, Turkish | none | - | not built: no text by date, 28 December 2026 |
| - | [Croatia](https://narodne-novine.nn.hr/) (Narodne novine) | each act as published, since 1990, with ELI addresses | its [page on access](https://narodne-novine.nn.hr/data_access_hr.aspx) invites programs | HTML, PDF | Croatian | none | - | not built: a gazette without consolidated texts, 28 December 2026. One act can be read with `fazan sources get` |
| - | [Kazakhstan (Adilet)](https://adilet.zan.kz/) | per act, every version by day, with the start of each change under the article | the terms allow use with the source named, and forbid programs that overload the site | JSON behind the pages | Russian, Kazakh | none | - | not built: on 27 December 2026 the server refused Fazan by its own name (403) on the calls that hold the texts, and search and the documented API need a key. With a key from the Institute of Legislation it could be compared by date |
| 18 | [Lithuania (e-Seimas)](https://e-seimas.lrs.lt/) | the site lists the editions of an act; texts not tested | CC BY 4.0 for the open data | HTML | Lithuanian | to be shown | large | later |
| 18 | [Lithuania (e-Seimas)](https://e-seimas.lrs.lt/) | every edition of an act with its first and last day, and notes under each article: seen in the Civil Code on 27 December 2026 | CC BY 4.0 for the open data | HTML | Lithuanian | compare by date would be possible | large | not built: see the closed sources below |
| 19 | [Ireland (Revised Acts)](https://revisedacts.lawreform.ie/) and the tables of the [Irish Statute Book](https://www.irishstatutebook.ie/) | today's text of about 600 acts, with the changes of each section and the day each started | Oireachtas PSI licence for the acts, CC BY 4.0 for the notes | HTML | English | today's text, proven back to the last change of the section | medium | built: `fazan law ie`. The Commission also lists dated PDFs of earlier revisions, which could give older wordings: not built |
| 20 | [Germany](https://www.gesetze-im-internet.de/) | none: the new federal portal plans earlier versions for 2028 | no licence named; the ministry offers the files for programs | XML | German | today's text; an earlier day only when the whole act was not changed since | small | built: `fazan law de`, today's text, earlier days mostly not proven |
| 21 | [Poland](https://api.sejm.gov.pl/eli/) | consolidated texts every year or so; their footnotes date each change since the text before | not found | API, PDF | Polish | compare by date from the first consolidated text since 2012 | large | built: `fazan law pl`. Between two neighbouring texts, 1,900 articles of three acts were compared: none differed without a note, and for 18 the tool could not tell. An act changed since its last text stays unknown from that day |
| 22 | [Ukraine](https://zakon.rada.gov.ua/) | listed; answered "too many requests" when tested | CC BY 4.0 | API | Ukrainian | to be shown | medium | later |
| 23 | [Brazil](https://normas.leg.br/) | every wording, but dated by the day the law was signed | CC BY 4.0 | API | Portuguese | find and read. By date it would be wrong: article 406 of the Civil Code is about two months early | small | later |
| 24 | [Romania](https://legislatie.just.ro/) | pages by date, but a new date can be only a note of the editors | none found | HTML, SOAP | Romanian | find and read | large | later |
| 25 | [Norway](https://lovdata.no/) (free files at [api.lovdata.no](https://api.lovdata.no/)) and [Sweden](https://data.riksdagen.se/) | today's text, with the changes of each section | NLOD 2.0; Sweden asks to be named | files, JSON | own | today's text, proven back to the last change of the section | medium | built: `fazan law no`, `fazan law se` |
| 25 | [Costa Rica](https://sinalevi.go.cr/) (SINALEVI) | the whole text after each change, dated by the signature of the changing act; the record of each act has its start | none found | JSON, HTML | Spanish | compare by date, by the starts of the acts | medium | built: `fazan law cr` |
| 25 | [Mexico](https://www.diputados.gob.mx/LeyesBiblio/) | today's text of the federal laws, with the day of publication of each change and the transitional articles of the decrees since 1998 | none found | PDF | Spanish | today's text, proven back to the last change of the article | medium | built: `fazan law mx` |
| 25 | [Uruguay](https://www.impo.com.uy/) | today's text with notes of the changes; Ley 14.219 on leases is for subscribers only | [its terms](https://www.impo.com.uy/politica-de-privacidad-y-seguridad/) forbid to copy or reproduce the information | HTML | Spanish | none | small | not built: the terms, 27 December 2026 |
| 25 | [Argentina](https://www.infoleg.gob.ar/) (InfoLEG) | today's text; most notes under an article name the changing act and the day it was published, some its start | its [legal notice](https://www.infoleg.gob.ar/?page_id=762) reserves the updated texts, allows strictly personal use only, and forbids links and their inclusion in databases without written leave. The foot of the home page says Creative Commons BY 2.5 Argentina | HTML | Spanish | today's text, proven back to the last change | medium | not built: the legal notice, 28 December 2026. The Ministry of Justice could be asked which of the two counts |
| 25 | [Malta](https://legislation.mt/) | today's text, or as published | differ | HTML or API | own | find and read; `fazan sources get` does this already for most | small to medium | later |

## Swiss cantons

Tested on 27 December 2026. 19 of the 26 cantons publish their laws with one program, LexWork, which gives each version of a law as JSON with its first and last day. One module reads them all, `fazan law ch-be` and so on. Texts from before a canton went over to it are PDFs and are not compared: the year below is the one of the first readable text of the tax act.

| Canton | Dated texts | Language of the texts | State |
|---|---|---|---|
| [Bern](https://www.belex.sites.be.ch) | the tax act: readable since 2016 | German or French | built: compare by date |
| [Aargau](https://gesetzessammlungen.ag.ch) | the tax act: readable since 2010 | German | built: compare by date |
| [Basel-Stadt](https://www.gesetzessammlung.bs.ch) | the tax act: readable since 2011 | German | built: compare by date |
| [Basel-Landschaft](https://bl.clex.ch) | the tax act: readable since 2011 | German | built: compare by date |
| [St. Gallen](https://www.gesetzessammlung.sg.ch) | the tax act: readable since 2013 | German | built: compare by date |
| [Glarus](https://gesetze.gl.ch) | the tax act: readable since 2013 | German | built: compare by date |
| [Graubünden](https://www.gr-lex.gr.ch) | the tax act: readable since 2014 | German or Italian | built: compare by date |
| [Luzern](https://srl.lu.ch) | the tax act: readable since 2016 | German | built: compare by date |
| [Solothurn](https://bgs.so.ch) | the tax act: readable since 2011 | German | built: compare by date |
| [Thurgau](https://www.rechtsbuch.tg.ch) | the tax act: readable since 2013 | German | built: compare by date |
| [Valais](https://lex.vs.ch) | the tax act: readable since 2018 | German or French | built: compare by date |
| [Fribourg](https://bdlf.fr.ch) | the tax act: readable since 2018 | German or French | built: compare by date |
| [Appenzell Ausserrhoden](https://ar.clex.ch) | the tax act: readable since 2011 | German | built: compare by date |
| [Appenzell Innerrhoden](https://ai.clex.ch) | the tax act: readable since 2017 | German | built: compare by date |
| [Zug](https://bgs.zg.ch) | the tax act: readable since 2012 | German | built: compare by date |
| [Schaffhausen](https://rechtsbuch.sh.ch) | the tax act: readable since 2024 | German | built: compare by date |
| [Nidwalden](https://gesetze.nw.ch) | the tax act: readable since 2021 | German | built: compare by date |
| [Obwalden](https://gdb.ow.ch) | the tax act: readable since 2013 | German | built: compare by date |
| [Uri](https://rechtsbuch.ur.ch) | the tax act: readable since 2025 | German | built: compare by date |
| [Zürich](https://www.zh.ch/de/politik-staat/gesetze-beschluesse/gesetzessammlung.html) | each text of an act since about 1995, by quarterly supplement: PDFs since about 2003, web pages before | German | built: compare by date, from the PDFs. The first day comes from the number of the supplement and must be the one printed on the pages, since the site gives some wrong days and files |
| [Genève](https://silgeneve.ch) | the site offers the last version and earlier ones ("Version -1", "Versions -n"); not tested | French | not built: no terms seen on the first page. `robots.txt` asks for five seconds between requests and leaves only the folders of the texts open |
| Schwyz, Vaud, Neuchâtel, Jura, Ticino | not looked at | German, French, Italian | not built: not known to use LexWork |

## Australian states and territories

Looked at on 27 December 2026. "Built" means that a real comparison was run.

| State | Dated wording | Terms | Access | Level | Status |
|---|---|---|---|---|---|
| [Queensland](https://www.legislation.qld.gov.au/) | per act, every version; readable by section from November 2014 in the tenancy act and from December 2015 in the Criminal Code, older ones are converted PDFs | CC BY 4.0 | XML, JSON without documentation; a bot check stands before the site and let the documents through | compare by date | built: compare by date, where the version is not a PDF |
| [Tasmania](https://www.legislation.tas.gov.au/) | per act, every version from about February 1997; does not mark sections that have not started | CC BY 4.0 | XML, JSON without documentation | compare by date | built: compare by date, with the start of young acts open |
| [South Australia](https://www.legislation.sa.gov.au/) | per act, versions with first and last day; RTF from November 2003 in the tenancy act, PDF only before | CC BY 4.0, with a set disclaimer beside each copy | RTF, PDF; ten seconds between requests; its search refuses programs, its lists of titles answer | compare by date | built: compare by date, where the version has an RTF file |
| [Western Australia](https://www.legislation.wa.gov.au/) | per act, versions with first and last day, from November 2005 in the tenancy act; leaves out what has not started | CC BY 4.0 | HTML, Word, PDF for each version | compare by date | built: compare by date |
| [Victoria](https://www.legislation.vic.gov.au/) | numbered versions with their days; files not tested | all rights reserved; the authorised versions are "for personal use only" | Word, PDF; `robots.txt` closes such files on the main host | to be shown | later: the terms need a decision first |
| [Northern Territory](https://legislation.nt.gov.au/) | the page of an act gives today's text and a history; older reprints are a list of their own, not tested | anyone may publish the legislation, accurately, without the arms and without calling it official ([terms](https://legislation.nt.gov.au/en/Footer/Terms-of-Use), read on 28 December 2026) | Word, PDF | to be shown | later: the terms allow it, a reader is not written |
| [New South Wales](https://legislation.nsw.gov.au/), [Australian Capital Territory](https://www.legislation.act.gov.au/) | not seen | not seen | a block page | none | not possible: they refuse programs |

## Austrian states

Tested on 27 December 2026. Regulations of single towns and the decisions about these laws are not covered.

| States | Dated wording | Terms | Access | Level | Status |
|---|---|---|---|---|---|
| [Vienna, Lower Austria, Upper Austria, Salzburg, Tyrol, Vorarlberg, Styria, Carinthia and Burgenland](https://www.ris.bka.gv.at/Land/) (RIS) | per section, with begin and end, from the day each state took its law up; Lower Austria from 2015, Vienna mostly from 2014 | CC BY 4.0; one request in two seconds | API | compare by date, with days that stay open | built: compare by date. A day stays open where RIS lists a change and has no wording for it |

## German states

Tested on 27 December 2026. Building, police, school, neighbour and press law is law of the states. Each state has a collection of its own.

| State | Dated texts | Terms | State of the work |
|---|---|---|---|
| [Nordrhein-Westfalen](https://recht.nrw.de/) | each version of an act with its first day; the police act is listed from 2000 and readable from 2002. Some older versions are PDFs, a few cannot be shown | nothing forbids it; `robots.txt` open | built: compare by date |
| [Sachsen](https://www.revosax.sachsen.de/) | each version of an act with its first and last day; the police act from 1991 | nothing forbids it | built: compare by date |
| [Bayern](https://www.gesetze-bayern.de/) | today's text, and a register of the articles that each change touched | reuse allowed, also for money | built: today's text, an earlier day only when nothing touched the article since |
| [Brandenburg](https://bravors.brandenburg.de/) | earlier wordings of an act, but without the day on which each one started | nothing found; asks for 20 seconds between requests | not built: a comparison by date would need the start from each changing act |
| [Niedersachsen](https://voris.wolterskluwer-online.de/) | not looked at | the site [reserves text and data mining](https://voris.wolterskluwer-online.de/nutzungsvorbehalt) under § 44b UrhG | not built: closed to programs |
| [Bremen](https://www.transparenz.bremen.de/) | not looked at | the page of terms answered with an error of its database, twice | not built |
| [Baden-Württemberg](https://www.landesrecht-bw.de/), [Berlin](https://gesetze.berlin.de/) | not looked at | both run on the portal of juris. Every page carries `tdm-reservation: 1`, which reserves automated reading. The `robots.txt` of Berlin lets in named search engines only. The written terms open only inside the application and were not read | not built: closed to programs |
| Hessen, Rheinland-Pfalz, Saarland, Sachsen-Anhalt, Schleswig-Holstein, Thüringen, Hamburg, Mecklenburg-Vorpommern | not looked at | said to run on the portal of juris too; not opened | not built |

## US states: statutes

Tested on 26 December 2026. The court rulings, regulations and local rules of the states are not covered.

| State | Dated wording | Terms | Access | Level | Status |
|---|---|---|---|---|---|
| [Texas](https://statutes.capitol.texas.gov/) | per section, any day since 2004 | not found | JSON without documentation | compare by date | built: compare by date |
| [Florida](https://www.flsenate.gov/Laws/Statutes) | yearly editions from 1997, and the acts | not found | HTML, PDF | compare by date, with days that stay open | built: compare by date from 1998 |
| [Pennsylvania](https://www.palegis.us/statutes/consolidated) | today's text with a dated history | not found | HTML, 5 seconds between requests | today's text, proven back to the last change | built: proven back to the last change |
| [California](https://leginfo.legislature.ca.gov/) | archives of each session, with the first day of each text | public domain | parts of large zip files; the site for readers asks for a human check | compare by date, with holes between archives | built: compare by date from 2011, and earlier where the text has not changed since |
| [Missouri](https://revisor.mo.gov/main/Home.aspx) | per section, each version with its days; some old ones missing | "Terms of Use: TBD", all rights reserved | HTML, two lists of all sections | compare by date | built: compare by date from 1940, where the versions are there |
| [Utah](https://le.utah.gov/xcode/code.html) | per section, each version with its days since 2014 | personal use, or with attribution | XML, 10 seconds between requests | compare by date | built: compare by date from 2014 |
| [Iowa](https://www.legis.iowa.gov/law/iowaCode) | yearly editions, one file for each section, and the acts | not found | PDF | compare by date, with days that stay open | built: compare by date from 2011 |
| [Indiana](https://iga.in.gov/laws) | yearly editions, one file for each chapter; later starts are marked with their day | not found | PDF, JSON; the pages need JavaScript | compare by date, with days that stay open | built: compare by date from July 2017; the acts are not read |
| [Connecticut](https://www.cga.ct.gov/current/pub/titles.htm) | a revision each odd year from 2019, a supplement each even year, with a history and often the day of a change | not found | HTML, PDF | compare by date, with days that stay open | built: compare by date from 2019 |
| [District of Columbia](https://code.dccouncil.gov/us/dc/council/code) | the files of each day of publication since 18 October 2021, with the first day of each law | public domain; no program on the site, by its own request | XML on GitHub | compare by date, with days that stay open while an emergency act is not in the words | built: compare by date from 18 October 2021, and earlier where the history names no later change |
| [Minnesota](https://www.revisor.mn.gov/statutes/) | yearly editions, and the acts with a first day under each section | no copyright claimed | HTML | compare by date, with days that stay open | built: compare by date from 2009 |
| [Washington](https://app.leg.wa.gov/rcw/) | yearly editions of a section from 2023 | claims copyright in the code | PDF | yearly editions | later: the owner decides |
| [Arizona](https://www.azleg.gov/arstitle/) | one version only: the text as it will be on 1 January after the last session, with no history and no first day | "All Rights Reserved", no licence; `robots.txt` asks for 120 seconds between requests | HTML | address only | left out: the site does not say which day its words belong to, so not even today's can be proven |
| [Hawaii](https://www.capitol.hawaii.gov/) | one edition with a year only ("2025"); the history gives years, no days | not found | the site for readers asks for a human check. `data.capitol.hawaii.gov` answers without one, but it is the same whole site under a second name, and no official page was found that offers it for files | address only | left out: reading the second name would go around the check of the first |
| [Wyoming](https://wyoleg.gov/StateStatutes) | one version only: no history except for repeals, and no day up to which the text goes | not found; the annotated edition is lent by LexisNexis for non-commercial use | a PDF for each title | address only | left out: the file does not say which day its words belong to, so not even today's can be proven. The one read (title 27) was made on 8 May 2026 |
| [North Dakota](https://ndlegis.gov/general-information/north-dakota-century-code) | one version only: no history except for repeals | not checked | a PDF for each chapter | address only | left out for this reason: without a history no day can be proven |
| [Wisconsin](https://docs.legis.wisconsin.gov/), [Oregon](https://www.oregonlegislature.gov/), [Massachusetts](https://malegislature.gov/), [Kentucky](https://legislature.ky.gov/), [Nebraska](https://nebraskalegislature.gov/), [Idaho](https://legislature.idaho.gov/), [Rhode Island](https://www.rilegislature.gov/) | not tested; Wisconsin and Oregon keep old editions, by their documentation | not checked | no connection from here | not tested | later |
| [Virginia](https://law.lis.virginia.gov/vacode/) | today's text and the next; the acts up to 2024 tell when they started | not settled: the state claims the text and offers a web service | JSON, 10 seconds between requests | today's text, proven back to the last change | built: proven back to the last change; the days after a change of 2025 or later stay open |
| [Maryland](https://mgaleg.maryland.gov/mgawebsite/Laws/Statutes) | yearly editions from 2019, and the acts, named by open data on each session | not found | PDF, JSON | compare by date, with days that stay open | built: compare by date from 2019 |
| [Louisiana](https://legis.la.gov/legis/LawSearch.aspx) | today's text; the pages of the acts tell when they started | not found; the site calls its text not official | HTML forms | today's text, proven back to the last change | built: proven back to the last change |
| [South Carolina](https://www.scstatehouse.gov/code/statmast.php) | today's text with a dated history | copying allowed without permission; the site speaks of personal use | HTML | today's text, proven back to the last change | built: proven back to the last change |
| [Delaware](https://delcode.delaware.gov/) | today's text and the next; the session laws tell when they started | "All Rights Reserved", no other terms found | HTML | today's text, proven back to the last change | built: proven back to the last change; not the Uniform Commercial Code |
| [Kansas](https://ksrevisor.gov/ksa.html) | today's text; the history gives the first day of the last act | not found; the site calls its text not official | HTML, JSON for the search | today's text, proven back to the last change | built: proven back to the last change; the acts are not read |
| [South Dakota](https://sdlegislature.gov/Statutes) | today's text for a day that the site names; the history and the acts tell when they started | no licence found; the printed code prevails | JSON, PDF | today's text, proven back to the last change | built: proven back to the last change |
| [West Virginia](https://code.wvlegislature.gov/) | today's text without a day; the bills as passed prove it, their list can miss one | no terms on reuse; no warranty | HTML | today's text, proven back to the last change | built: proven back to the last change; not even today where the words are not those of the last bill listed |
| [Oklahoma](https://www.oklegislature.gov/osStatuesTitle.aspx) | today's text with a dated history; it can be ahead of today | not found | one RTF file for a title, up to 10 MB; `robots.txt` closes the site to robots | today's text, proven back to the last change | built: proven back to the last change |
| [Maine](https://legislature.maine.gov/statutes/) | today's text, with marks for what starts later; the acts tell when they started | the state reserves all rights to the text; no terms on use found | HTML, JSON, PDF | today's text, proven back to the last change | built: proven back to the last change; many acts of 2009 to 2018 have no first day there |
| [Montana](https://mca.legmt.gov/bills/mca/index.html) | an edition after each regular session, online from 1995, and a book with the first day of each act from 2009 | not found | HTML, PDF | compare by date, with days that stay open | built: compare by date from 2011; the acts are not read |
| [Vermont](https://legislature.vermont.gov/statutes/) | today's text, with marks for what starts later; the history has the first day of most acts, and a young act without one is read | no rule on use by programs but the pace in `robots.txt` | HTML, JSON, PDF | today's text, proven back to the last change | built: proven back to the last change; half a minute between requests |
| [New York](https://legislation.nysenate.gov/) | weekly since 2014, by its documentation | any purpose | API with a free key | compare by date | waits for a key |
| [Virginia regulations](https://law.lis.virginia.gov/admincode/) | today's text; the history under each section gives the first day of every change ("eff. September 24, 2025") | as the statutes: not settled | HTML page for each section, 10 seconds between requests | today's text, proven back to the last change | later: the site does not say up to which issue of the Virginia Register it is worked in, and it was not found how it shows emergency regulations |
| [Minnesota Rules](https://www.revisor.mn.gov/rules/) | a list of versions for each part since about 2014, by the day each was published electronically | as the statutes | HTML, PDF | compare by date, with days that stay open | later: the day of publication is not the day a rule took effect, which stands in the State Register |
| [Ohio](https://codes.ohio.gov/), [Michigan](https://www.legislature.mi.gov/) | versions of a section or monthly files, by their documentation | Ohio not found; Michigan allows programs at 1 request a second | no connection from here | not tested | later |
| [Illinois](https://www.ilga.gov/), [New Jersey](https://www.njleg.state.nj.us/) | today's text, by their documentation | not found | no connection from here | not tested | later |
| [Georgia](https://www.legis.ga.gov/), [North Carolina](https://www.ncleg.gov/), [Colorado](https://leg.colorado.gov/colorado-revised-statutes), [Tennessee](https://www.capitol.tn.gov/) | - | LexisNexis forbids programs (Georgia) | the others block programs or ask for a human check | address only | not possible now |

## Bodies, ranked the same way

| # | Body | Terms | Access | Level | Effort | Status |
|---|---|---|---|---|---|---|
| 1 | [Austrian courts (RIS)](https://www.ris.bka.gv.at/Judikatur/) | CC BY 4.0 | API: number, ECLI, words, dates | find and read | small after Austrian law | built: find and read |
| 2 | [German federal courts](https://testphase.rechtsinformationen.bund.de/) (rechtsinformationen.bund.de) | meant for reuse; licence not settled | API, trial service | find and read | small | built: find and read, from 2010 on |
| 3 | [UK tribunals](https://www.gov.uk/employment-tribunal-decisions) and the [CMA](https://www.gov.uk/cma-cases) (GOV.UK) | Open Government Licence | API | find and read | small | built: find and read |
| 4 | [French administrative courts](https://opendata.justice-administrative.fr/) | Open Licence 2.0 | JSON without documentation, monthly files | find and read | medium | built: find and read, from the end of 2021 on |
| 5 | [Dutch courts (Rechtspraak)](https://uitspraken.rechtspraak.nl/) | public domain, by the record on data.overheid.nl | API: by ECLI, or by court and day; no search by words | read by ECLI | small | built: read by ECLI, list by court and day |
| 5 | [Older US cases](https://case.law/), state and federal (Caselaw Access Project, Harvard) | CC0 1.0 | plain JSON and HTML files: by reporter citation; no search | read by citation | small | built: read by citation, to about 2011 to 2020 and with gaps. No official source, so `check` does not accept its text for a judgment; later history is not known |
| 6 | [US Supreme Court](https://www.supremecourt.gov/opinions/) (GovInfo, supremecourt.gov) | works of the US government | PDF by citation, lists since 2018 | find and read | medium | built: read by citation from 1791 on, by docket number and name since October 2018 |
| 7 | [Lower US federal courts](https://www.govinfo.gov/app/collection/uscourts) (GovInfo) | works of the US government | PDF by court and docket number; search with a free key | find and read | medium | built: 19 of 94 district courts have nothing there |
| 8 | [Polish courts (SAOS)](https://www.saos.org.pl/) | not read | API | find and read | small | later: a university runs the collection, not the courts, so it is no official source; the Supreme Administrative Court's own site cut the connection |
| 9 | [EFTA Court](https://eftacourt.int/cases) | not read | JSON, PDF | find and read | small | built: read by number, search by words, from 1994. Some old PDFs are scans and are not saved |
| 10 | [European Banking Authority](https://www.eba.europa.eu/single-rule-book-qa), questions and answers | reuse allowed | page by number | read by number | small | built: read by number. The answers explain the law and bind nobody |
| 11 | [EPO Boards of Appeal](https://www.epo.org/en/case-law-appeals/decisions) | [no robots or bulk copying](https://www.epo.org/en/terms-of-use/terms-and-conditions-use-website-european-patent-office) | page by number | one decision at a time in a browser | small | no command |
| 12 | Constitutional courts of [Czechia](https://nalus.usoud.cz/), [Portugal](https://www.tribunalconstitucional.pt/tc/acordaos/), [France](https://www.conseil-constitutionnel.fr/les-decisions), [Italy](https://dati.cortecostituzionale.it/) | differ; the Portuguese one allows no commercial use | page by number and search, or one large file | search and read | small each | built: read by number, Portugal from 1983, France from 1958, Italy from 1956, Czechia. Search by words in all four |
| 13 | [Hague conventions](https://www.hcch.net/en/instruments/conventions): which state is bound | not commercial | HTML | find and read | medium | built: 17 conventions, for one state or between two, with reservations. Only the list of today |
| 14 | [UN treaties](https://treaties.un.org/): which state joined | personal use | XML | find and read | medium | built: the day a state joined and its reservations, not the day the treaty began to bind it |
| 15 | [International Court of Justice](https://www.icj-cij.org/decisions) | not commercial | HTML; the PDFs ask for a human check | list the decisions of a case | medium | built: the list, and filing of a PDF saved in a browser. Filing was tried on invented PDFs only |
| 16 | [Swedish courts](https://www.domstol.se/om-webbplatsen-och-digitala-kanaler/oppna-data/) | open data, no licence named | JSON API: number, words, days; some judgments as PDF | find and read | small | built: reports since 1981, judgments of the highest courts since March 2025. In reports of the labour and environmental courts Fazan cannot tell who speaks, and says so |
| 17 | [Hong Kong courts](https://legalref.judiciary.hk/) | private study and research; commercial use on request | HTML: neutral citation, words | find and read | small | built: read by citation, search by words, not by days |
| 18 | [Supreme Court of Estonia](https://rikos.rik.ee/Lahendid) | no terms found | HTML: number, words, days | find and read | small | built: read by number, search by words and days, 25 results at most. The oldest ruling read is of 1996 |
| 19 | [Czech Supreme Court](https://rozhodnuti.nsoud.cz/) | no terms found | HTML: number, ECLI, words, days | find and read | small | built: civil decisions since June 2000, criminal ones since 2002. The list of results gives no days |
| 20 | [Czech Supreme Administrative Court](https://vyhledavac.nssoud.cz/) | no terms found | HTML form: number, words | find and read | small | built: also decisions of the regional courts in administrative cases. Search by words, not by days |
| 21 | [US Board of Immigration Appeals and Attorney General](https://www.justice.gov/eoir/volume-29) | US government work | HTML lists by volume, PDF | find and read | small | built: precedent decisions from volume 10 on, by citation, with what the lists say of later ones. Volumes 10 to 20 are scans, and some cannot be read. Volumes before 10 have no list of their own |
| 22 | [Belgian courts (Juportal)](https://juportal.be/) | free of copyright | HTML by ECLI; the search has a check for people | read by ECLI | small | built: read by ECLI, and by number for the Constitutional Court. No search by words |
| 23 | [WIPO panels on domain names](https://www.wipo.int/amc/en/domains/) | CC BY 4.0, with exceptions | HTML and PDF by case number, words | find and read | small | built: read by number, search by words, not by days |
| - | [Court of Arbitration for Sport](https://jurisprudence.tas-cas.org/) | awards ["may not be published or reproduced by third parties, without the consent of CAS"](https://www.tas-cas.org/en/jurisprudence/archive) | JSON of the page itself, PDF | a person, in a browser | - | no command |
| - | [Law of the Sea Tribunal](https://www.itlos.org/en/main/cases/list-of-cases/) | personal, not commercial | HTML list by case, PDF; the check for people is only on the newsletter form | list the decisions of a case, read one | medium | later: many PDFs print English and French on facing pages, and one link that was tried is dead |
| - | [African Court on Human and Peoples' Rights](https://ajudata.african-court.org/) | no terms found | HTML list of 497 decisions, PDF in up to six languages | find and read | medium | later |
| 24 | [New York courts](https://www.nycourts.gov/reporter/) | not found: the page on copyright shows a check for people | HTML page for each slip opinion number, from the end of 2003; the search has a check for people | read one by number | small | done: `fazan law courts text us-ny`. The trial court decisions numbered 30000 to 39999 are scans, badly read, and stay out |
| 25 | [Supreme Court of Japan](https://www.courts.go.jp/hanrei/search2/index.html) | lawful use; judgments free of copyright | HTML form and PDF, in Japanese | search by one word or two, read by number | medium | done: `fazan law courts search\|text jp`. The lower courts on the same site are left out: their texts set out at length what the parties say |
| 25 | [Illinois courts](https://www.illinoiscourts.gov/top-level-opinions/) | no terms found | list with a search in the full text and by days; PDF; says whether a text is slip, released or final | find and read | medium | done: `fazan law courts search\|text us-il`, from 2011 |
| 26 | [South Dakota Supreme Court](https://ujs.sd.gov/supreme-court/opinions/) | no terms read: the disclaimer opens only in a browser | list by year, PDF | find by name, read by number | small | done: `fazan law courts search\|text us-sd`, from 2006 |
| 27 | [Maine Supreme Judicial Court](https://www.courts.maine.gov/courts/sjc/opinions.html) | no terms found | PDF at an address made of the number; the page with the list breaks off for programs | read by number | small | done: `fazan law courts text us-me`, from 2019 |
| 28 | [Washington State courts](https://www.courts.wa.gov/opinions/) | no terms found | lists by year, an information sheet and a PDF for each opinion | find by name, read by docket number | small | done: `fazan law courts search\|text us-wa`, from 2013; slip opinions |
| - | [California courts](https://courts.ca.gov/about/terms-use) | personal, not commercial; no "bots" or "similar data gathering and extraction tools" | PDF for the last months | a person, in a browser | - | not possible: the terms |
| - | [Delaware courts](https://courts.delaware.gov/terms.aspx) | permission is needed "to reproduce or otherwise use" what the site holds | list and PDF | a person, in a browser | small | not built: the terms |
| - | [Hawaii courts](https://www.courts.state.hi.us/opinions_and_orders/opinions) | the terms of the state forbid "any automated means" | list and PDF | a person, in a browser | - | not possible: the terms |
| - | [Iowa courts](https://www.iowacourts.gov/iowa-courts/supreme-court/supreme-court-opinions) | conditions in `robots.txt`: search yes, training no, AI use "reference" | list by case number from 2017, PDF | find and read | small | not built: the owner has to decide what "reference" allows |
| - | [Colorado Supreme Court](https://www.coloradojudicial.gov/supreme-court/opinions) | not found | one page with the opinions of about the last year, PDF; older ones on another service | read by number, the last year only | small | later |
| - | Courts of Florida and Montana | not found | the lists are made by a program in the browser | - | - | not studied further |
| - | Courts of Arizona, Arkansas, Connecticut, Kansas, Maryland, Massachusetts, Minnesota, Missouri, Nevada, New Hampshire, New Jersey, New Mexico, North Carolina, North Dakota, Tennessee, Vermont, Virginia, Wisconsin, Wyoming | not read | refused, a block page or a check for people on 28 December 2026 | a person, in a browser | - | not possible now |
| - | Courts of Alaska, Indiana, Louisiana, Ohio, Oklahoma, Utah | not read | no answer on 28 December 2026 | - | - | not possible now |
| - | [Swiss Federal Supreme Court](https://www.bger.ch/) | not read | the pages with the decisions answer programs with a block page (Incapsula) | a person, in a browser | - | not possible now |
| - | [Irish courts](https://judgments.courts.ie/) | [free to reproduce](https://www.courts.ie/organisation-information/re-use-of-information), but the Courts Service "reserves the right to block spiders and other automated agents", and `robots.txt` closes the whole site | HTML and PDF: neutral citation, words, days | find and read | small | not built: the terms point to `robots.txt`, so the owner has to decide |
| - | Finnish courts ([Finlex](https://www.finlex.fi/en/case-law)) | CC BY 4.0 | the open interface has the decisions of the Chancellor of Justice and two ombudsmen, none of a court; the pages for people hold the text only in the code of the page | - | medium | later |

## Figures and open data

Tested on 27 December 2026. They are data, never law.

| Publisher | What | Command |
|---|---|---|
| [Eurostat](https://ec.europa.eu/eurostat/data/database), [INE (Spain)](https://www.ine.es/), [UNHCR](https://www.unhcr.org/refugee-statistics/) | all tables in their catalogues; asylum figures | `fazan stats eurostat`, `ine`, `unhcr` |
| [European Central Bank](https://data.ecb.europa.eu/) | key interest rates since 1999, euro reference rates by day, all datasets by code | `fazan stats ecb rate`, `fx`, `search`, `data` |
| [Bank of England](https://www.bankofengland.co.uk/boeapps/database/) | Bank Rate by day since 1975, other series by code | `fazan stats boe rate`, `data` |
| [ONS (UK)](https://www.ons.gov.uk/) | time series such as RPI, CPI and GDP | `fazan stats ons search`, `data` |
| [BLS (US)](https://www.bls.gov/data/) | consumer prices, unemployment and other series by code | `fazan stats bls data` |
| [World Bank](https://data.worldbank.org/) | indicators by country and year | `fazan stats worldbank search`, `data` |
| [ILO](https://ilostat.ilo.org/) | labour statistics (ILOSTAT) | `fazan stats ilo search`, `data` |
| [OECD](https://data-explorer.oecd.org/), [IMF](https://data.imf.org/) | tables of their public catalogues | `fazan stats oecd`, `imf`: `search`, `dims`, `data` |
| [Banco de España](https://www.bde.es/) | legal interest, late-payment interest and the reference rates of home loans on a day; other series by code | `fazan stats bde rate`, `data` |
| [Bundesbank](https://www.bundesbank.de/en) | the German base rate (Basiszinssatz) of a day; other series by code | `fazan stats bundesbank rate`, `data` |
| [US Federal Reserve](https://www.federalreserve.gov/) | federal funds rate, prime rate and Treasury yield for a day | `fazan stats fed rate` |
| Offices of [Sweden](https://www.scb.se/en/), [Norway](https://www.ssb.no/en), [Finland](https://stat.fi/en), [Iceland](https://statice.is/), [Estonia](https://stat.ee/en), [Latvia](https://stat.gov.lv/en), [Slovenia](https://www.stat.si/StatWeb/en) and [North Macedonia](https://www.stat.gov.mk/) | their open tables | `fazan stats scb`, `ssb`, `statfin`, `statice`, `statee`, `statlv`, `statsi`, `makstat`: `search`, `dims`, `data` |
| [Switzerland](https://www.bfs.admin.ch/) | its tables by number, without a search, and those of stats.swiss | `fazan stats bfs`, `stats-swiss` |
| [INSEE (France)](https://www.insee.fr/en/) | time series by number, such as the rent index | `fazan stats insee data` |
| [ISTAT (Italy)](https://www.istat.it/en/) | its tables. Slow: five questions a minute are allowed | `fazan stats istat` |
| [Statistics Netherlands](https://www.cbs.nl/en-gb) | its tables, with Dutch titles | `fazan stats cbs` |
| [Statistics Canada](https://www.statcan.gc.ca/en/) | its tables | `fazan stats statcan` |
| UN [development goals](https://unstats.un.org/sdgs/dataportal) and [UNdata](https://data.un.org/) | goal series by country; UNdata has only six tables, for few countries | `fazan stats sdg`, `undata` |
| Open data portals of the [EU](https://data.europa.eu/), 22 countries and 10 regions and cities, and 22 more countries through the EU portal | find a set, see its licence and files, save one file | `fazan law open-data` |

The portals read directly: [EU](https://data.europa.eu/), [Austria](https://www.data.gv.at/), [Canada](https://open.canada.ca/), [Denmark](https://www.opendata.dk/), [Finland](https://avoindata.suomi.fi/), [France](https://www.data.gouv.fr/), [Germany](https://www.govdata.de/), [Ireland](https://data.gov.ie/), [Italy](https://www.dati.gov.it/), [Japan](https://data.e-gov.go.jp/), [Luxembourg](https://data.public.lu/), [Netherlands](https://data.overheid.nl/), [Portugal](https://dados.gov.pt/), [Switzerland](https://opendata.swiss/), [UK](https://www.data.gov.uk/), [US](https://catalog.data.gov/), [Chile](https://datos.gob.cl/), [Colombia](https://www.datos.gov.co/), [Hong Kong](https://data.gov.hk/), [Norway](https://data.norge.no/), [Sweden](https://www.dataportal.se/), [Ukraine](https://data.gov.ua/), [Uruguay](https://catalogodatos.gub.uy/). Regions and cities: [Andalusia](https://www.juntadeandalucia.es/datosabiertos/portal/), [Barcelona](https://opendata-ajuntament.barcelona.cat/), [Catalonia](https://analisi.transparenciacatalunya.cat/), [City of Madrid](https://datos.madrid.es/), [Region of Madrid](https://datos.comunidad.madrid/), [New South Wales](https://data.nsw.gov.au/), [Ontario](https://data.ontario.ca/), [Quebec](https://www.donneesquebec.ca/), [Queensland](https://www.data.qld.gov.au/), [Victoria](https://www.data.vic.gov.au/).

Left out: the WHO, whose terms allow its data only for public health purposes, and the BIS, whose service did not answer and whose terms allow no commercial use. Among the statistics offices: [Denmark](https://www.dst.dk/en) and [Australia](https://www.abs.gov.au/), which did not answer; Moldova, Greenland and the Faroe Islands, which refused or failed; Croatia and the Basque Country, whose terms we could not find; Kosovo, Åland and the Philippines, whose terms we have not checked. Among the portals: Mexico, whose terms allow personal use only; Israel and the UN's HDX, whose terms we could not read; Australia and New Zealand, which show a browser check; Brazil, Korea and India, which want an account; Singapore and London, whose search ignores the words; Argentina, South Africa and Istanbul, which gave no usable answer; Peru, Indonesia, Kenya and the Basque Country, where we found no search for programs.

## Sources that need a key or an account

Checked on 27 December 2026. Keys stay with you: Fazan reads them from environment variables, and `fazan doctor` lists the names. Never post a key.

| Source | What it opens | Where to get the key | Status in Fazan |
|---|---|---|---|
| [EUIPO](https://euipo.europa.eu/eSearch/) (EU) | EU trademarks | [Developer portal](https://dev.euipo.europa.eu/), free. It asks for proof of identity | command ready, not yet tried with a key |
| [OEPM](https://consultas2.oepm.es/LocalizadorWeb/) (Spain) | Spanish trademarks | [Web services of the OEPM](https://www.oepm.es/es/sobre-OEPM/servicios-al-ciudadano/servicios-gratuitos/Servicios-web-de-la-OEPM/acceso-a-servicios-web/), free | command ready, not yet tried with a key |
| [INPI](https://data.inpi.fr/) (France) | French trademarks, and EU and WIPO marks in force | [Account, then API access](https://data.inpi.fr/espace_personnel/acces), free | command ready, not yet tried with a key |
| [USPTO](https://tsdr.uspto.gov/) (US) | one US trademark record | [API manager](https://account.uspto.gov/api-manager/), free | command ready, not yet tried with a key |
| [GovInfo](https://www.govinfo.gov/) (US) | search of the lower federal courts | [api.data.gov](https://api.data.gov/signup/), free, comes at once | command ready. Reading a decision needs no key |
| [Wayback Machine](https://web.archive.org/) | saving a page today | [Internet Archive](https://archive.org/account/s3.php), free account | command ready. Reading old copies needs no key |
| [BLS](https://www.bls.gov/data/) (US) | more figures for each question | [Registration](https://data.bls.gov/registrationEngine/), free | works without a key, 25 questions a day. With `BLS_API_KEY` 500, not yet tried with a key |
| [Légifrance](https://www.legifrance.gouv.fr/) (France) | French law by date | [PISTE](https://piste.gouv.fr/registration), free ([about the API](https://www.data.gouv.fr/dataservices/legifrance)) | not built: needs a key to test |
| [New York State Senate](https://legislation.nysenate.gov/) (US) | New York law by date | [Open Legislation](https://legislation.nysenate.gov/), free | not built: needs a key to test |
| [Ley Chile](https://www.bcn.cl/leychile/) (Chile) | Chilean law | [Web service](https://www.bcn.cl/leychile/consulta/legislacion_abierta_web_service) | not built: needs a key to test |
| [New Zealand Legislation](https://www.legislation.govt.nz/) | New Zealand law | [By email to contact@pco.govt.nz](https://www.legislation.govt.nz/learn-more/legislation-data/api-terms-of-use/) | not built: needs a key to test |
| [Korean law](https://open.law.go.kr/) | Korean law | [open.law.go.kr](https://open.law.go.kr/), with a registered address | not built: needs a key to test |
| [PISRS](https://pisrs.si/) (Slovenia) | Slovenian law | permission of the government's legislation office | not built: needs the permission |
| [dados.gov.br](https://dados.gov.br/) (Brazil) | open data of Brazil | an account on the portal | not built: answers 401 without a key |
| [data.go.kr](https://www.data.go.kr/) (South Korea) | open data of Korea | [Registration](https://auth.data.go.kr/sso/common-signup), for Korean nationals and companies registered there | not built: needs a key to test |
| [data.gov.in](https://www.data.gov.in/) (India) | open data of India | [Login, then register](https://www.data.gov.in/help) | not built: needs a key to test |
| [US Census](https://www.census.gov/data.html) | US census data | [Key signup](https://api.census.gov/data/key_signup.html), free | not built: needs a key |
| [BEA](https://www.bea.gov/data) (US) | US national accounts | [Signup](https://apps.bea.gov/API/signup/), free | not built: needs a key |
| [FRED](https://fred.stlouisfed.org/) (US) | US and other economic series | [API keys](https://fredaccount.stlouisfed.org/apikeys), with an account | not built: needs a key |
| [EIA](https://www.eia.gov/) (US) | US energy figures | [Registration](https://www.eia.gov/opendata/register.php) | not built: needs a key |
| [e-Stat](https://www.e-stat.go.jp/en) (Japan) | Japanese statistics | [Registration](https://www.e-stat.go.jp/en/mypage/user/preregister) | not built: needs an account |
| [KOSIS](https://kosis.kr/eng/) (South Korea) | Korean statistics | [Open API](https://kosis.kr/openapi/), with an account | not built: needs a key |
| [INEGI](https://www.inegi.org.mx/) (Mexico) | Mexican indicators | [Token by email](https://www.inegi.org.mx/app/desarrolladores/generatoken/Usuarios/token_Verify) | not built: needs a key |
| [Local Data Bank](https://api.stat.gov.pl/Home/BdlApi) (Poland) | Polish local figures | [About the API](https://api.stat.gov.pl/Home/BdlApi), free | not built: works without a key, with lower limits |
| [Central bank](https://evds3.tcmb.gov.tr/) and [TurkStat](https://veriportali.tuik.gov.tr/en) (Turkey) | Turkish figures | not found yet | not built: we do not know yet if a key is needed |
| [Find Case Law](https://caselaw.nationalarchives.gov.uk/) (UK) | a command for UK judgments | [Licence of The National Archives](https://caselaw.nationalarchives.gov.uk/apply-for-a-licence), free | single judgments open in a browser |

## Not possible now, and why

| Source | Reason | What would open it |
|---|---|---|
| [France, Légifrance](https://www.legifrance.gouv.fr/) | the site shows a human check. The official API wants a free key, the open data is a file of 1.2 GB | a free PISTE key from the user |
| [Chile, Ley Chile](https://www.bcn.cl/leychile/) | the service now wants a key | a free key |
| [New Zealand](https://www.legislation.govt.nz/) | the API wants a personal key, the site a browser check | a free key |
| [Slovenia, PISRS](https://pisrs.si/) | its interface for programs needs a permission and a key from the government's legislation office; the site then refused our requests | the permission |
| [South Korea](https://open.law.go.kr/) | key and registered address | a key |
| [Hungary, njt.hu](https://njt.hu/) | ends the connection of programs, and of the browser of an agent app too | the publisher |
| [Iceland](https://www.althingi.is/lagasafn/), [Cyprus](https://www.cylaw.org/), [Lithuania's e-tar.lt](https://www.e-tar.lt/) | a human check or a block page | the publisher |
| [Lithuania, e-Seimas](https://e-seimas.lrs.lt/) | on 27 December 2026 its pages of single acts answered, but the search by title was refused twice, the second time with a block page. Its `robots.txt` sends AI agents to a copy of the data on e-tar.lt, which had shown a block page itself. The [open data](https://get.data.gov.lt/datasets/gov/lrsk/teises_aktai) (CC BY 4.0) holds editions with their first and last day, but questions with a filter got no answer in 15 to 90 seconds | the publisher's leave to search, or open data that answers a question for one act |
| [Canada, laws-lois.justice.gc.ca](https://laws-lois.justice.gc.ca/) | a browser check | not needed: the same department publishes the data |
| Canada: [Québec](https://www.legisquebec.gouv.qc.ca/), [Alberta](https://kings-printer.alberta.ca/), [Nova Scotia](https://nslegislature.ca/) | refused programs or did not answer on 27 December 2026 | the publishers |
| [Peru](https://spij.minjus.gob.pe/) | did not answer | another try |
| [Colombia](https://www.suin-juriscol.gov.co/) | the terms forbid reproduction | permission |
| [Singapore](https://sso.agc.gov.sg/) | the terms let programs in only from 3 to 7 in the morning, local time | a decision on waiting |
| [Kenya, Kenya Law](https://new.kenyalaw.org/legislation/) (laws and judgments) | the site has dated versions of its acts, but the [terms](https://new.kenyalaw.org/terms-of-use/) of 12 October 2026 forbid automated scraping and bind each user to `robots.txt`. That file makes it a condition of access that texts are not given to an AI model (`ai-input=no`), and closes the judgments to programs. Read on 28 December 2026 | permission of the National Council for Law Reporting, or its API, which it opens on request |
| Sites on the same platform as Kenya Law: [Tanzania](https://tanzlii.org/), [Uganda](https://ulii.org/), [Namibia](https://namiblii.org/), [Zambia](https://zambialii.org/), [Seychelles](https://seylii.org/) | Tanzania's is a project of the judiciary, Uganda's names the law reporting department of the judiciary, and Namibia's is managed by the Ministry of Justice. Their terms bind users to `robots.txt`, which has the same `ai-input=no`. So do those of Zambia, whose site a research institute hosts. Seychelles showed a check page, so who runs it was not read. One look at each on 28 December 2026 | the publishers |
| [India, India Code](https://indiacode.gov.in/) | the terms of use forbid any automated access without written permission. The site has today's text of the central acts with notes on their changes. Read on 28 December 2026 | written permission of the Legislative Department |
| South Africa: [acts as passed](https://www.gov.za/documents/acts), [acts of the Department of Justice](https://www.justice.gov.za/legislation/acts/acts_full.html) | the terms allow copies for reference that is not commercial, but nothing official proves the wording of a day. The government site has the acts as passed, and for the amended text of the act we opened it sends readers to SAFLII. The department has amended texts of its own acts only. Of 16 opened on 28 December 2026, most were prints of the publisher Juta from 2009, 2012 or 2025, many with the start of each change, and one said up to which gazette it was complete. That one, a file of May 2025 for the Domestic Violence Act, ends in April 2023 and lacks an amending act of 2023 that the government site lists | an official text that says up to which day it is complete |
| [Norway, Lovdata](https://lovdata.no/) | earlier wordings are a paid service. Today's acts and central regulations are free files under NLOD 2.0, and `fazan law no` reads them | a subscription, for earlier wordings |
| [Bulgaria](https://dv.parliament.bg/), [Greece](https://www.et.gr/) | only the gazette is free | - |
| [UK Find Case Law](https://caselaw.nationalarchives.gov.uk/) | no command: the licence lets anybody read, search and download single judgments, and asks a licence for AI that works through many or for services built with it. One judgment at a time in a browser | a free licence from The National Archives |
| [Spanish CENDOJ](https://www.poderjudicial.es/search/indexAN.jsp) | no command: refuses programs, and the terms forbid bulk download. One judgment at a time in a browser | - |
| [CNMC](https://www.cnmc.es/), [International Criminal Court](https://www.icc-cpi.int/) | their sites refuse AI agents or programs | the publisher |
