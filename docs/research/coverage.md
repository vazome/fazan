# Which countries and bodies Fazan covers, and what is missing

Checked on 26 December 2026 by asking the official sources a few slow questions, without a key. "Tested" means that a request was sent and the answer read.

## How a source is judged

- **Compare by date:** the official source gives the wording of a provision on a past date, so `fazan compare` can set the dates of a case side by side.
- **Find and read:** a law or decision can be found and saved, without its earlier wordings. A court decision has one text and one date, so this is the most a court can have.
- **Address only:** `fazan sources find` names the official site. The agent opens it in a browser that the user sees, or the user does.
- **Not possible:** the terms forbid it, a human check stands in front, the site refuses the connection, or it wants a key that nobody has given.

A `robots.txt` alone does not close a source. It is written for crawlers, and Fazan asks one question for one person. Its pace is kept. Several sources first put down as closed for that reason were opened again and tested: the Dutch search, the German and Polish court decisions, the US regulations by day, and the laws of Belgium, Latvia and Lithuania.

## What the code covered before this work

| Whose law | Level | Command |
|---|---|---|
| Spain (state law, and regional acts that the BOE consolidates) | compare by date | `fazan law boe` |
| European Union | compare by date | `fazan law eu` |
| United Kingdom | compare by date | `fazan law uk` |
| Spanish Constitutional Court, Catalan gazette, Spanish data protection agency | find and read | `fazan law es` |
| Court of Justice of the EU, European Parliament, Commission infringement cases | find and read | `fazan law eu` |
| European Court of Human Rights, its executed judgments, anti-torture committee, Social Charter | find and read | `fazan law hudoc` |
| UN treaty bodies | find and read | `fazan law un` |
| Trademark registers of the EU, Spain, France and the US | find and read, with a free key | `fazan law trademark` |
| Records of US cities and states (portals on Socrata) | find a set, read the rows of one building, case, licence or day; no law | `fazan law us-data` |
| 13 more countries, by a title or number in an open dataset | a lead to the official address | `fazan sources find COUNTRY --law` |

## Countries, ranked by use against effort and permission

| # | Country | Dated wording | Terms | Access | Language | Level it can reach | Effort | Status |
|---|---|---|---|---|---|---|---|---|
| 1 | Austria (RIS) | per section, with begin and end | CC BY 4.0; one request in two seconds | API | German | compare by date | small | built: compare by date |
| 2 | Italy (Normattiva) | per article, with begin and end | CC BY 4.0; say that it is not authentic and free | API | Italian | compare by date | medium | built and tested on saved answers; not joined, since the site stopped answering before the live run |
| 3 | Netherlands (BWB) | per act; begin date on each article | CC0 | XML files, search | Dutch | compare by date | medium | built: compare by date |
| 4 | Switzerland (Fedlex) | per act; readable files from 2021 in the act tested | free, for money only in improved form | SPARQL, XML | German, French, Italian | compare by date from the first readable file | medium | built: compare by date from the first readable file, 2019 to 2021 for most acts |
| 5 | US federal regulations (eCFR) | per section and day, from about January 2017 | public domain | API | English | compare by date; court rulings are not shown | medium | built: compare by date from 3 January 2017 |
| 5 | US federal statutes (US Code) | per section: a yearly edition since 1994, and today's text with its last public law; the history under each section dates every change | public domain | HTML | English | compare by date; court rulings are not shown | medium | built: compare by date from about 1994, earlier where nothing changed since. A day between two changes of one year can be missing |
| 6 | Belgium (Justel) | per act: every archived version | free reuse, also commercial; name source and date | HTML | French, Dutch | compare by date | medium | built: compare by date |
| 7 | Portugal (Diário da República) | per article; its own dates are those of publication, and the tool works out the start | free access for all; reuse not mentioned | JSON without documentation | Portuguese | compare by date | large | built: compare by date |
| 8 | Luxembourg (Legilux) | per act, for 1,431 consolidated acts | CC BY | SPARQL, XML | French | compare by date where consolidated | small after Switzerland | built: compare by date |
| 9 | Canada, federal | per act, from February 2021 | Open Government Licence | XML that the Justice Department publishes on GitHub | English, French | compare by date from 2021 | medium | built: compare by date from about 2021 |
| 10 | Australia, federal | per act, from about 1997 in the act tested | CC BY 4.0 | API, ePub | English | compare by date | medium | built: compare by date, where the register has a file |
| 11 | Finland (Finlex) | per version, with traps | CC BY 4.0 | API, XML | Finnish, Swedish | compare by date | medium | built: compare by date |
| 12 | Estonia (Riigi Teataja) | per act, every version from June 2002 | CC BY-SA 4.0 in the open data portal | JSON search, XML | Estonian | compare by date | small | built: compare by date from June 2002 |
| 13 | Czechia (e-Sbírka) | per act, every version since publication | no rights claimed, like CC0, in the open data record | SPARQL, one JSON file | Czech | compare by date | medium | built: compare by date, also Czechoslovak acts from 1918 |
| 14 | Slovakia (Slov-Lex) | per act, every version since publication | not found for these pages | HTML, JSON search | Slovak | compare by date | medium | built: compare by date, also Czechoslovak acts from 1945 |
| 15 | Latvia (Likumi.lv) | per act | silent | HTML | Latvian | compare by date | medium | built: compare by date, with the versions the site keeps |
| 16 | Japan (e-Gov) | per act, every version from April 2017 | PDL 1.0, also commercial | API | Japanese | compare by date | medium | built: compare by date from April 2017 |
| 17 | Hong Kong | per section, from 1997 | commercial use allowed; indemnity clause | parts of large zip files; the site itself sends programs to a browser check | English, Chinese | compare by date | medium | built: compare by date; the rules of amending ordinances stay an open point |
| 18 | Lithuania (e-Seimas) | the site lists the editions of an act; texts not tested | CC BY 4.0 for the open data | HTML | Lithuanian | to be shown | large | later |
| 19 | Ireland (Revised Acts) | dated PDFs of whole acts | CC BY 4.0 | HTML, PDF | English | find and read; compare later | large | later |
| 20 | Germany | none: the new federal portal plans earlier versions for 2028 | licence not settled | API | German | find and read | small | later |
| 21 | Poland | none: consolidated announcements | not found | API, PDF | Polish | find and read | medium | later |
| 22 | Ukraine | listed; answered "too many requests" when tested | CC BY 4.0 | API | Ukrainian | to be shown | medium | later |
| 23 | Brazil | every wording, but dated by the day the law was signed | CC BY 4.0 | API | Portuguese | find and read. By date it would be wrong: article 406 of the Civil Code is about two months early | small | later |
| 24 | Romania | pages by date, but a new date can be only a note of the editors | none found | HTML, SOAP | Romanian | find and read | large | later |
| 25 | Sweden, Denmark, Croatia, Malta, Uruguay, Argentina, Mexico, India, South Africa | today's text, or as published | differ | HTML or API | own | find and read; `fazan sources get` does this already for most | small to medium | later |

## US states: statutes

Tested on 26 December 2026. The court rulings, regulations and local rules of the states are not covered.

| State | Dated wording | Terms | Access | Level | Status |
|---|---|---|---|---|---|
| Texas | per section, any day since 2004 | not found | JSON without documentation | compare by date | built: compare by date |
| Florida | yearly editions from 1997, and the acts | not found | HTML, PDF | compare by date, with days that stay open | built: compare by date from 1998 |
| Pennsylvania | today's text with a dated history | not found | HTML, 5 seconds between requests | today's text, proven back to the last change | built: proven back to the last change |
| California | archives of each session, with the first day of each text | public domain | parts of large zip files; the site for readers asks for a human check | compare by date, with holes between archives | built: compare by date from 2011, and earlier where the text has not changed since |
| Missouri | per section, each version with its days; some old ones missing | "Terms of Use: TBD", all rights reserved | HTML, two lists of all sections | compare by date | built: compare by date from 1940, where the versions are there |
| Utah | per section, each version with its days since 2014 | personal use, or with attribution | XML, 10 seconds between requests | compare by date | built: compare by date from 2014 |
| Iowa | yearly editions, one file for each section, and the acts | not found | PDF | compare by date, with days that stay open | built: compare by date from 2011 |
| Indiana | yearly editions, one file for each chapter; later starts are marked with their day | not found | PDF, JSON; the pages need JavaScript | compare by date, with days that stay open | built: compare by date from July 2017; the acts are not read |
| Connecticut | a revision each odd year from 2019, a supplement each even year, with a history and often the day of a change | not found | HTML, PDF | compare by date, with days that stay open | built: compare by date from 2019 |
| District of Columbia | the files of each day of publication since 18 October 2021, with the first day of each law | public domain; no program on the site, by its own request | XML on GitHub | compare by date, with days that stay open while an emergency act is not in the words | built: compare by date from 18 October 2021, and earlier where the history names no later change |
| Minnesota | yearly editions, and the acts with a first day under each section | no copyright claimed | HTML | compare by date, with days that stay open | built: compare by date from 2009 |
| Washington | yearly editions of a section from 2023 | claims copyright in the code | PDF | yearly editions | later: the owner decides |
| Arizona | one version only: the text as it will be on 1 January after the last session, with no history and no first day | "All Rights Reserved", no licence; `robots.txt` asks for 120 seconds between requests | HTML | address only | left out: the site does not say which day its words belong to, so not even today's can be proven |
| Hawaii | one edition with a year only ("2025"); the history gives years, no days | not found | the site for readers asks for a human check. `data.capitol.hawaii.gov` answers without one, but it is the same whole site under a second name, and no official page was found that offers it for files | address only | left out: reading the second name would go around the check of the first |
| Wyoming | one version only: no history except for repeals, and no day up to which the text goes | not found; the annotated edition is lent by LexisNexis for non-commercial use | a PDF for each title | address only | left out: the file does not say which day its words belong to, so not even today's can be proven. The one read (title 27) was made on 8 May 2026 |
| North Dakota | one version only: no history except for repeals | not checked | a PDF for each chapter | address only | left out for this reason: without a history no day can be proven |
| Wisconsin, Oregon, Massachusetts, Kentucky, Nebraska, Idaho, Rhode Island | not tested; Wisconsin and Oregon keep old editions, by their documentation | not checked | no connection from here | not tested | later |
| Virginia | today's text and the next; the acts up to 2024 tell when they started | not settled: the state claims the text and offers a web service | JSON, 10 seconds between requests | today's text, proven back to the last change | built: proven back to the last change; the days after a change of 2025 or later stay open |
| Maryland | yearly editions from 2019, and the acts, named by open data on each session | not found | PDF, JSON | compare by date, with days that stay open | built: compare by date from 2019 |
| Louisiana | today's text; the pages of the acts tell when they started | not found; the site calls its text not official | HTML forms | today's text, proven back to the last change | built: proven back to the last change |
| South Carolina | today's text with a dated history | copying allowed without permission; the site speaks of personal use | HTML | today's text, proven back to the last change | built: proven back to the last change |
| Delaware | today's text and the next; the session laws tell when they started | "All Rights Reserved", no other terms found | HTML | today's text, proven back to the last change | built: proven back to the last change; not the Uniform Commercial Code |
| Kansas | today's text; the history gives the first day of the last act | not found; the site calls its text not official | HTML, JSON for the search | today's text, proven back to the last change | built: proven back to the last change; the acts are not read |
| South Dakota | today's text for a day that the site names; the history and the acts tell when they started | no licence found; the printed code prevails | JSON, PDF | today's text, proven back to the last change | built: proven back to the last change |
| West Virginia | today's text without a day; the bills as passed prove it, their list can miss one | no terms on reuse; no warranty | HTML | today's text, proven back to the last change | built: proven back to the last change; not even today where the words are not those of the last bill listed |
| Oklahoma | today's text with a dated history; it can be ahead of today | not found | one RTF file for a title, up to 10 MB; `robots.txt` closes the site to robots | today's text, proven back to the last change | built: proven back to the last change |
| Maine | today's text, with marks for what starts later; the acts tell when they started | the state reserves all rights to the text; no terms on use found | HTML, JSON, PDF | today's text, proven back to the last change | built: proven back to the last change; many acts of 2009 to 2018 have no first day there |
| Montana | an edition after each regular session, online from 1995, and a book with the first day of each act from 2009 | not found | HTML, PDF | compare by date, with days that stay open | built: compare by date from 2011; the acts are not read |
| Vermont | today's text, with marks for what starts later; the history has the first day of most acts, and a young act without one is read | no rule on use by programs but the pace in `robots.txt` | HTML, JSON, PDF | today's text, proven back to the last change | built: proven back to the last change; half a minute between requests |
| New York | weekly since 2014, by its documentation | any purpose | API with a free key | compare by date | waits for a key |
| Ohio, Michigan | versions of a section or monthly files, by their documentation | Ohio not found; Michigan allows programs at 1 request a second | no connection from here | not tested | later |
| Illinois, New Jersey | today's text, by their documentation | not found | no connection from here | not tested | later |
| Georgia, North Carolina, Colorado, Tennessee | - | LexisNexis forbids programs (Georgia) | the others block programs or ask for a human check | address only | not possible now |

## Bodies, ranked the same way

| # | Body | Terms | Access | Level | Effort | Status |
|---|---|---|---|---|---|---|
| 1 | Austrian courts (RIS) | CC BY 4.0 | API: number, ECLI, words, dates | find and read | small after Austrian law | built: find and read |
| 2 | German federal courts (rechtsinformationen.bund.de) | meant for reuse; licence not settled | API, trial service | find and read | small | built: find and read, from 2010 on |
| 3 | UK tribunals and the CMA (GOV.UK) | Open Government Licence | API | find and read | small | built: find and read |
| 4 | French administrative courts | Open Licence 2.0 | JSON without documentation, monthly files | find and read | medium | built: find and read, from the end of 2021 on |
| 5 | Dutch courts (Rechtspraak) | public domain, by the record on data.overheid.nl | API: by ECLI, or by court and day; no search by words | read by ECLI | small | built: read by ECLI, list by court and day |
| 5 | Older US cases, state and federal (Caselaw Access Project, Harvard) | CC0 1.0 | plain JSON and HTML files: by reporter citation; no search | read by citation | small | built: read by citation, to about 2011 to 2020 and with gaps. No official source, so `check` does not accept its text for a judgment; later history is not known |
| 6 | US Supreme Court (GovInfo, supremecourt.gov) | works of the US government | PDF by citation, lists since 2018 | find and read | medium | built: read by citation from 1791 on, by docket number and name since October 2018 |
| 7 | Lower US federal courts (GovInfo) | works of the US government | PDF by court and docket number; search with a free key | find and read | medium | built: 19 of 94 district courts have nothing there |
| 8 | Polish courts (SAOS) | not read | API | find and read | small | later: a university runs the collection, not the courts, so it is no official source; the Supreme Administrative Court's own site cut the connection |
| 9 | EFTA Court | not read | JSON, PDF | find and read | small | built: read by number, search by words, from 1994. Some old PDFs are scans and are not saved |
| 10 | European Banking Authority, questions and answers | reuse allowed | page by number | read by number | small | built: read by number. The answers explain the law and bind nobody |
| 11 | EPO Boards of Appeal | [no robots or bulk copying](https://www.epo.org/en/terms-of-use/terms-and-conditions-use-website-european-patent-office) | page by number | one decision at a time in a browser | small | no command |
| 12 | Constitutional courts of Czechia, Portugal, France, Italy | differ; Portuguese not found | page by number, or one large file | read by number | small each | built: read by number, Portugal from 1983, France from 1958, Italy from 1956, Czechia. No search |
| 13 | Status of Hague and UN treaties | not commercial | HTML | find and read | medium | later |

## Figures and open data

Tested on 27 December 2026. They are data, never law.

| Publisher | What | Command |
|---|---|---|
| Eurostat, INE (Spain), UNHCR | all tables in their catalogues; asylum figures | `fazan stats eurostat`, `ine`, `unhcr` |
| European Central Bank | key interest rates since 1999, euro reference rates by day, all datasets by code | `fazan stats ecb rate`, `fx`, `search`, `data` |
| Bank of England | Bank Rate by day since 1975, other series by code | `fazan stats boe rate`, `data` |
| ONS (UK) | time series such as RPI, CPI and GDP | `fazan stats ons search`, `data` |
| BLS (US) | consumer prices, unemployment and other series by code | `fazan stats bls data` |
| World Bank | indicators by country and year | `fazan stats worldbank search`, `data` |
| ILO | labour statistics (ILOSTAT) | `fazan stats ilo search`, `data` |
| OECD, IMF | tables of their public catalogues | `fazan stats oecd`, `imf`: `search`, `dims`, `data` |
| Open data portals of the EU and 15 countries, and 25 more countries through the EU portal | find a set, see its licence and files, save one file | `fazan law open-data` |

Left out: the WHO, whose terms allow its data only for public health purposes, and the BIS, whose service did not answer. Among the portals: Mexico, whose terms allow personal use only; Israel and the UN's HDX, whose terms we could not read; Australia and New Zealand, which show a browser check; Brazil, which wants a key.

## Not possible now, and why

| Source | Reason | What would open it |
|---|---|---|
| France, Légifrance | the site shows a human check. The official API wants a free key, the open data is a file of 1.2 GB | a free PISTE key from the user |
| Chile, Ley Chile | the service now wants a key | a free key |
| New Zealand | the API wants a personal key, the site a browser check | a free key |
| Slovenia, PISRS | its interface for programs needs a permission and a key from the government's legislation office; the site then refused our requests | the permission |
| South Korea | key and registered address | a key |
| Hungary, njt.hu | ends the connection of programs, and of the browser of an agent app too | the publisher |
| Iceland, Cyprus, Lithuania's e-tar.lt | a human check or a block page | the publisher |
| Canada, laws-lois.justice.gc.ca | a browser check | not needed: the same department publishes the data |
| Peru | did not answer | another try |
| Colombia | the terms forbid reproduction | permission |
| Singapore | the terms let programs in only from 3 to 7 in the morning, local time | a decision on waiting |
| Norway, Lovdata | earlier wordings are a paid service. Today's acts and central regulations are free files under NLOD 2.0, found on 27 December 2026 and not built yet | a subscription, for earlier wordings |
| Bulgaria, Greece | only the gazette is free | - |
| UK Find Case Law | no command: the licence lets anybody read, search and download single judgments, and asks a licence for AI that works through many or for services built with it. One judgment at a time in a browser | a free licence from The National Archives |
| Spanish CENDOJ | no command: refuses programs, and the terms forbid bulk download. One judgment at a time in a browser | - |
| CNMC, International Criminal Court | their sites refuse AI agents or programs | the publisher |
