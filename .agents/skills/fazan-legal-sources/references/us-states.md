# Statutes of US states

One section of a state's statutes, on the dates of a case, and for Iowa also one rule of its agencies. **Not here: court rulings, federal law, the regulations of the other states, city and county rules.** Any of these can decide the case, and a city can be stricter than its state: say in the answer what you did not look into.

```bash
fazan search --in us-tx property code late fee
fazan compare us-tx/PR 92.019
fazan law us-tx text us-tx/PR/92.019 --as-of 20190801
```

- **The number** is the code of the state, then the code, title or chapter: the table below shows it. A full usual citation works too: `"Tex. Prop. Code § 92.019"`. A citation without the state does not.
- **A provision** is one section. A paragraph such as `92.019(a)` gives the whole section.
- **Another state:** `fazan sources find "<state>"`. A state that is not in the table has no comparison here.

| State | Number | The words of a day are proven by |
|---|---|---|
| Texas | `us-tx/PR` + `92.019`: two letters for the code | the state's own text for any day since 1 January 2004 |
| Florida | `us-fl/83` + `83.57`: the chapter | yearly editions, and the act that made a change; from 1 January 1998 |
| Pennsylvania | `us-pa/68` + `5105`: the title | today's text and its dated history, back to the last change only |
| California | `us-ca/CIV` + `1950.5`: three or four letters for the code | archives of the codes, one for each two-year session since 2011 |
| Missouri | `us-mo/290` + `290.502`: the chapter | versions with their first and last day, since 1940 where the site has them |
| Utah | `us-ut/41` + `41-6a-502`: the title | versions with their first and last day, since 1 January 2014 |
| Iowa | `us-ia/92` + `92.7`: the chapter | yearly editions, each for its 1 January only, and the act that made a change; from 1 January 2011 |
| Indiana | `us-in/22` + `22-2-2-4`: the title; the section has four parts | yearly editions, each for its 1 July, with the days that they print beside a text; from 1 July 2017 |
| Connecticut | `us-ct/31` + `31-58`: the title | yearly editions, each for its 1 January, and the day in the history or in the act; from 1 January 2019 |
| District of Columbia | `us-dc/32` + `32-1003`: the title | the council's files of each day of publication since 18 October 2021, with the first day of each law |
| Minnesota | `us-mn/504B` + `504B.178`: the chapter | yearly editions, and the act that made a change; from 1 January 2009 |
| Virginia | `us-va/55.1` + `55.1-1204`: the title | today's text and the acts in its history, back to the last change only |
| Maryland | `us-md/GRP` + `8-203`: the letters of the site for the article | yearly editions, and the act that made a change; from 1 January 2019 |
| Louisiana | `us-la/RS` + `14:19`: `RS`, or `CC`, `CCP`, `CCRP`, `CE`, `CHC` for the codes | today's text and the acts in its history, back to the last change only |
| South Carolina | `us-sc/41` + `41-10-30`: the title | today's text and its dated history, back to the last change only |
| Delaware | `us-de/25` + `5514`: the title | today's text and the acts in its history, back to the last change only |
| Kansas | `us-ks/58` + `58-2550`: the chapter | today's text and the first day of the last act, back to that act only |
| South Dakota | `us-sd/43` + `43-32-24`: the title | today's text and the acts in its history, back to the last change only |
| West Virginia | `us-wv/21` + `21-5C-2`: the chapter | today's text, found again in the bill that made it, from the first day of this bill only |
| Oklahoma | `us-ok/41` + `115`: the title | today's text and its dated history, back to the last change only |
| Maine | `us-me/26` + `664`: the title | today's text and the acts in its history, back to the last change only |
| Montana | `us-mt/39` + `39-3-409`: the title | editions after each regular session, and the first day of each act; from 1 January 2011 |
| Vermont | `us-vt/21` + `384`: the title | today's text and the acts in its history, back to the last change only |
| New York | `us-ny/RPP` + `235-B`: the three letters of the site for the law | the text published by that day, since 22 September 2014; needs a free key |

## What stops you, and why

- **"does not prove the words of this date":** no words are shown for that day, and the comparison stays incomplete. Do not fill the hole with the words of another day. The open point names the acts or the page where a person can look.
- **"court rulings, federal law ..."** appears in every comparison. Look for them, or say that you did not, with the link of the open point.
- **"more than one text with the number":** two acts of one session can each change or add a section, and both are law. Say which one fits the case.
- **"the text says that it or a part of it expires":** the words are still printed after their last day.
- **"a note of the source speaks of a ruling":** a court struck the section or an act behind it. Read the ruling before you rely on the words.
- **"what they say about older cases could not be read here":** the act that made a change often says whether it covers leases, accidents or suits from before it. Ask the person to open the address and look for a section on its application.

## Which date counts

Under RULES stand the sections of the acts that say when a change starts and for whom, such as "applies only to a lease entered into on or after". Quote the one that fits. When an act gives only its first day, whether it reaches older contracts is a question of the state's case law: leave it open.

## Texas

- Search ranks nothing. Name the code first (`property code late fee`) to look in that code only.
- The site says on its page how far it has worked in the last session. A change that the site has not worked in yet is told as an open point.
- Laws outside the codes (Vernon's Civil Statutes) and the constitution are not read.

## Florida

- An edition comes out in the summer or later. Until it does, the comparison warns that changes of this year can be missing.
- The notes of the editors give acts and their first days. They are not law: quote the act.
- When neither the edition nor a plain sentence of the act gives the first day, the day stays open.

## Pennsylvania

- Only the Consolidated Statutes (`Pa.C.S.`) are here. Much law, among it the Landlord and Tenant Act, stands outside them and is cited as `P.S.`: the search does not find it, and that does not mean there is none.
- A first day such as "eff. 60 days" was counted by program from the day of the act. The comparison says so when the day of the case lies beside it.

## California

- The first question fetches up to 25 MB for each session it needs, and keeps it.
- A text that began after one archive and was replaced before the next appears in neither. Section 1950.5 of the Civil Code between April and December 2025 is such a case: it is told as not proven.
- The newest archive is some days or weeks old: the open point gives the day.
- The acts are not read, so every change has an open point with the address of its bill. **Never open leginfo.legislature.ca.gov with a program:** it asks for a human check. The addresses are for the person.
- `in force since` is the operative day when the history gives one, else the effective day.

## Missouri

- The Revisor says that some old versions are missing. When the history names an act that fits no version, or older law than the oldest version, the day is told as not proven.
- Search looks through the headnotes only, not through the text of the sections: try the words of a title.
- The Revisor calls the text on the site unofficial. The certified text is in the printed Revised Statutes.
- The acts are not read. The open point gives the session laws of the year, one large file: ask the person to look in it for the bill.
- **"NO FISHING!"** is the site's answer to a wrong address and to too many requests. It does not say that a section is missing. Wait, and try once more.
- The words can name a later day of their own, such as a rate "effective January 1". `in force since` is the day the version began.

## Utah

- The site asks for ten seconds between two requests, so a comparison can take a minute or two. Let it run.
- Only the version of today names its act. For an older change the open point gives the first day and the page with the session laws of each year.
- `text of the act since 2014-01-01` means that the version is older than the records: how much older, the site does not say.
- A renumbered section is told as not in force, with its new number: compare that one too. When a section begins late, the rule can have stood under another number before.
- The site also lists versions that were replaced before their first day. They were never law and are left out.

## Iowa

- The site says that an edition covers its whole year. It does not: acts start on 1 July unless they name a day, and the edition was made before. Do not quote an edition for a day after 1 January by hand.
- When the act names no day, the program takes 1 July by Iowa Code § 3.7 and says so. Look at the act when the case lies near that day.
- Some files of older acts are damaged. Then the open point gives the address of the act.
- A note such as "For future amendment to subsection 1, effective July 1, 2027" is told as an open point: the words printed are still the old ones.

### Iowa Administrative Code

The rules of the agencies of Iowa: `us-ia/iac-875` + `4.2` is rule 4.2 of agency 875. `"Iowa Admin. Code r. 875-4.2"` works too. `fazan search --in us-ia` gives sections of the Iowa Code first, then rules.

- **What proves a day:** the edition of every second week since 2 July 2008, and the history under each rule with the first day of each filing. Before July 2010 the history under the chapter helps.
- **Never quote an edition by hand.** It shows a change on the day it is printed, five weeks or more before it starts. The program takes the older file until that day.
- **Emergency rules** can hold some weeks before they are printed. The program finds them in a later edition and says so. An objection ends such a rule after 180 days.
- **"the site notes on ARC ...":** the review committee delayed the filing or objected to it, for the whole or a part. No words are shown for two years after its first day: read the note in the tracker of the site.
- **"it dropped out of the code":** a chapter can end by an act or an order, without a filing. Then the last day is not known, and the days around it stay open.
- **Another number:** the agencies got new numbers in 2023 and later, and chapters were moved. A rule is not followed to its old number: search for a table of old and new numbers in the first chapter of the agency.
- **A bot check** can come in place of a page. The tool stops and does not answer it. Wait some minutes, or ask the person to open the page.
- Pictures and forms in a rule are not shown; the open point says where to look. Waivers for single persons are not read.

## Indiana

- Search looks in one title: name it first by a word of its name or its number (`labor minimum wage`, `22 minimum wage`). Without it the command lists the titles.
- When a section changed in the session of a year, its words from January to June of that year are not proven, unless the edition prints the day itself. The open point names the act.
- Two texts can stand side by side with their days. The one that starts later is not shown as law before its day.
- The site has no plain address for an act: open its page of acts and choose the year and number.
- A special session can change the law after the edition of the year came out: the comparison warns of that until the next edition.

## Connecticut

- The revision of an odd year has all sections. The supplement of an even year has only those that changed: one that it leaves out reads as before.
- For the time after the newest edition the words come from that edition, and an open point says so. When the search of the legislature names an act of this year for the section, no words are shown for today: ask the person to open the search.
- A text that starts later appears in the edition under "On and after ...". It is shown from its day on. When another act changed it before that day, the days between are not proven.
- Under RULES stand the starts that the sections of an act give for themselves. They can also say whom the change covers: "(Effective October 1, 2021, and applicable to ...)".
- Acts of special sessions are not read: the open point names them.

## District of Columbia

- **Emergency acts (90 days) and temporary acts (225 days) change the code.** When the words hold one, the open point says so and links to the permanent text. When they do not, the day is not proven, and the open point names the act: ask the person to read it.
- A law often waits until the budget has the money for it. Until then the code keeps the old words, and the notes say so. A comparison can stay open for the weeks before such a law was worked in.
- A budget act can reach back ("shall apply as of ..."). The rules print what it says on that. Whether it reaches the case is for the reader.
- Days before October 2021 are shown only when the history names no later change.
- The files come from GitHub, which answers 60 questions an hour without a login. **Never read code.dccouncil.gov with a program:** the council asks for that. The addresses are for the person.
- The search looks through headings only: use words of a chapter title, such as `minimum wage`.

## Minnesota

- An edition comes out in autumn and also prints words that start later, not always with a note. The day comes from the "EFFECTIVE DATE" in the act.
- When an act names no day, it started on 1 August by section 645.02 of the statutes, or on 1 July if it spends money. The comparison says when a day was counted this way.
- "Upon federal approval", "whichever is later" and the like leave the day open for three years. So does a section with parts that start on two days, between these days.
- Headings of sections and subdivisions are not law: do not rest an argument on them.
- Until the edition of a year is out, a past day of that year is not proven.

## Virginia

- The history gives the year and chapter of an act and no day. Section 1-214 of the Code starts the acts of a regular session on 1 July, "unless a subsequent date is specified". So Fazan reads the act: without a clause on its start it is 1 July, with a plain one it is the day named there.
- Acts since 2025 cannot be read by a program here, nor those of special sessions be counted. After such a change a past day stays "not proven" for three years. Today's words are shown all the same. Ask the person to open the act and look at its last clauses.
- The site warns that its history can leave out acts whose words have expired. Every past day has an open point on that.
- A version with "Effective July 1, 2027" in its title is never shown before that day.
- Title 55 became Title 55.1 in October 2019, and other titles moved too: the old numbers are not found.
- Search goes by the names of titles, chapters and sections, not by the text. Name the title first: `fazan search --in us-va 55.1 rental agreement`.
- "Section 2" of an act is its second enactment clause.
- Ten seconds pass between two requests, so a comparison can take a minute.

## Maryland

- An edition holds the law as it is in effect on 1 January. The one of the next year comes out in the autumn, and the site shows people this newest one: it can be ahead of today by a change that starts on 1 January. Fazan takes the day from the acts, and does not serve such a change early.
- When two editions differ, the open data on the session name the acts on the section (a file of about 8 MB for each year). An act with more than one first day, or none in plain words, leaves the days of its year open.
- A text marked "EFFECTIVE UNTIL JUNE 30, 2029 PER CHAPTER 678 OF 2024" stands beside the one that follows it. On the day of that mark itself the words stay open: some acts end with it and others begin on it. "TAKES EFFECT OCTOBER 1, 2025" marks a text that begins on its day.
- Sections have no titles on the site. The Laws of Maryland, not the code, are the official text.
- The Constitution, the public local laws and the regulations (COMAR) are not read.

## Louisiana

- `us-la/RS/14:19` is La. R.S. 14:19 and `us-la/CC/2315` article 2315 of the Civil Code. `CCP` is the Code of Civil Procedure, `CCRP` of Criminal Procedure, `CE` of Evidence, `CHC` the Children's Code.
- The history gives a first day only for some acts. For the others Fazan opens the page of the act, which names it. "Effective date: See Act" leaves the days after the act open for three years.
- The original act of an old section is not in its history. So a day before the first act listed is "not proven", not "not yet in force".
- The site says up to which session it is updated, and works the later acts in one by one. Until that is done, every date after that session has an open point: ask the person to look for later acts on the section.
- The site says that its texts are "not official or authoritative".
- The constitution, the rules of the chambers and the Administrative Code are not read.

## South Carolina

- The history gives the first day of an act ("eff May 18, 2026"), for old acts often only the year. A young act without a day leaves the days after it open.
- "Section effective until January 1, 2027" stands above a text that has another one beside it. Each is shown only for its own days. When only a paragraph has two wordings, the whole section stays open: read the page with the person.
- The act is read for its rules only when the history names its bill, as in "Act No. 184 (H.3569)". For older acts the comparison names the act, and its rules on older cases are to be looked for by hand.
- The code there is not official: the printed one is. The site says up to which session it is current.
- The constitution, the regulations and acts outside the code are not read.

## Delaware

- The history links to the session laws, which give the day an act was approved. An act that says nothing on its start is in force from its enactment (glossary of the Legislative Drafting Manual of the General Assembly). A start that hangs on something else, or more than one, leaves the days after the act open for three years.
- "[Effective until Mar. 9, 2027]" in a heading marks a text with another one beside it. Each is shown only for its own days. A mark without a day ("until fulfillment of the contingency") leaves the section open.
- The site says up to which day its code has the acts. A later date has an open point.
- Sections with a dash in the number (the Uniform Commercial Code in Title 6) are not read, nor the constitution, the regulations and the charters of cities.
- Search goes by the names of titles, chapters and sections, not by the text. Name the title first: `fazan search --in us-de 25 landlord obligations`.

## Kansas

- Numbers can have a comma or small letters: `79-32,110`, `16a-1-101`, `74-99b01`. Write them as they are.
- The history ends with the first day of the last act ("L. 2009, ch. 115, § 1; July 1."). An act must contain the whole section that it amends (article 2, § 16 of the constitution), so that day proves the words.
- "CAUTION: Section was amended by ..., to be effective on July 1, 2028" is a note of the revisor. From that day on the words are not shown. "Section was amended multiple times ..., see also 40-3403c" means that a second text is law under another number: compare that one too.
- The acts are not read. The session laws are on the site of the secretary of state: ask the person to look there for a rule on older cases.
- The site says up to which session it goes. It calls its version unofficial: the printed one counts.
- The constitution and the regulations are not read.

## South Dakota

- The history names a first day when it is not the usual one ("eff. Mar. 17, 2011"). Without it an act of a regular session starts on 1 July by SDCL 2-14-16. Fazan reads a young act to see that it says nothing else. If it does, or cannot be read, the days after it stay open for three years.
- An act "rejected" by the voters never held and is left out. Rules of the Supreme Court count as changes.
- The Code Commission may correct words without an act (SDCL 2-16-9). The history does not show it: for an old day, look at the printed code when a single word decides the case.
- The site says for which day its laws stand. A later date has an open point.
- In the rules of court (chapter 15-6) paragraphs such as `15-6-12(b)` are sections of their own. They are not read here, nor are the constitution and the administrative rules.
- Search goes by the names of titles, chapters and sections, not by the text. Name the title first: `fazan search --in us-sd 43 lease security deposit`.

## West Virginia

- The site names no day for its words, and its list of bills can miss one. So Fazan looks for the words in the bills as they were passed. The bill that holds them all proves them from its first day on.
- **"the words on the site are not those of the bills listed there"** blocks today too. The code can have a change from a bill that is not listed, or lack one that is. Compare the page with the bill at the address, together with the person.
- For the last twelve months an open point says that a change can be missing. Look in the Bill Status database for newer bills on the section.
- Bills from before the 1990s are scans and are not read. Then today's words are shown, resting on the site alone, and every past day stays open.
- A repealed section has only the year of its repeal, so the three years after it stay open.
- The rules in a bill on older cases are not read: the comparison gives the address of the bill.
- The search looks through the text of the sections. Name the chapter first to stay in it: `fazan search --in us-wv 37 security deposit`.
- The constitution, the legislative rules (CSR) and city ordinances are not read.

## Oklahoma

- The number is title and section: 41 O.S. § 115 is `us-ok/41/115`. The history gives most acts their first day ("eff. Nov. 1, 2015").
- **The file can be ahead of today:** an act is worked in when it is passed. "A change was made and starts later" means that the words of today are not shown there any more. Look for them in the act that the history names before the coming one.
- **"more than one text with the number":** two acts of one session changed the section without looking at each other, and both texts are law until the legislature joins them. When it does, the older texts give the words of the days before.
- An act without a day in the history leaves the days after it open for three years.
- The history names an act by year and chapter, and there is no plain address for it. Its rules on older cases are not read: ask the person to look for the chapter in the session laws of that year.
- The site says on which day its statutes were last updated. A later date has an open point.
- The first question on a title fetches its whole file, up to 10 MB, and keeps it.
- The search looks through one title. Name it first: `fazan search --in us-ok 41 security deposit`.
- The constitution, the rules of the courts in the appendixes and the Administrative Code are not read.

## Maine

- The history names each act by the first year of its legislature: "PL 2023, c. 640" was made in 2024. The act says when it starts. Without a day of its own it starts on the general day of its session, which the Revisor lists for the sessions since 2019. An emergency act starts when it is approved.
- An act of 2009 to 2018 without a day of its own leaves the three years after it open. The printed Laws of Maine have the general day on the title page.
- A paragraph marked "(TEXT EFFECTIVE UNTIL 1/01/27)" stands beside the one that follows it. Each is shown only for its own days, without the mark. "TEXT EFFECTIVE ON CONTINGENCY" and "CONFLICT" leave the section open.
- Some paragraphs repealed themselves on a day in their own words. The site drops them and does not say when. Fazan reads the act for the day; if it cannot, the days within ten years are not proven, and later ones have an open point.
- The site says up to which day it is current. A later date has an open point.
- The text is not certified: Maine Revised Statutes Annotated has the certified one.
- The Constitution, the private and special laws and the agency rules are not read.

## Montana

- The legislature meets in odd years, and an edition of the code follows each session. The first day of each act comes from "History and Final Status", a book of some hundred pages for each session: the first comparison fetches up to 4 MB for each one it needs, and keeps it.
- When one act changed a section in two steps, no edition may have the words between them. Then these days are "not proven". The newest edition can also have the words of a step that is still to come: then today is not proven either, and the open point names the act.
- "(Temporary)" and "(Effective January 1, 2027)" mark two texts side by side. Each is shown only for its own days. "On occurrence of contingency" and a mark on a single paragraph leave the section open.
- Laws made by vote (I.M., I.R.), those of special sessions and orders of the court have no first day there. They leave the three years after them open.
- The acts are printed only in large volumes and are not read. The open point gives the number of the bill: ask the person to look in it for "Applicability".
- The site changes its newest edition between sessions and gives the day of the last change. A later date has an open point.
- If the site differs from the printed code, the printed one prevails.
- Search goes by the names of titles, chapters, parts and sections, not by the text. Name the title first: `fazan search --in us-mt 39 wages overtime`.
- The Constitution, the rules of court and the Administrative Rules are not read.

## Vermont

- The site asks for 30 seconds between two requests. The first section of a title takes about a minute, and each act that has to be read half a minute more. Do not run two commands for Vermont side by side: they wait for each other.
- The history gives the first day of an act as "eff. April 30, 2026". Without it an act starts on 1 July after it was passed (1 V.S.A. § 212). Fazan reads such an act when it is less than three years older than the day asked for, and shows the day as "not proven" if its clause is not plain.
- "2023, No. 181 (Adj. Sess.)" was made in 2024: the adjourned session is held in the year after the one it is named by.
- "[Effective until January 1, 2027]" and "[Effective January 1, 2027]" mark two texts side by side, of a section or of a subsection. Each is shown only for its own days. "or on effective date of rules" and "when contingency met" leave the section open.
- Only the newest two acts, and those read for their start, are searched for rules on older cases. The comparison names the others.
- The site says up to which session it is current. A date in a later year has an open point.
- It is an unofficial copy. Vermont Statutes Annotated is the one that the site copies.
- Search looks through the text, in one title when its number comes first: `fazan search --in us-vt 9 security deposit`.
- Title 9A (the Uniform Commercial Code), the appendices with the charters of towns, the Constitution and the rules of agencies are not read.

## New York

- **It needs a key of the user:** `NYSENATE_API_KEY`, free, from https://legislation.nysenate.gov/ (a name and an email address). Never ask for it in the chat. Without it the command stops and says so.
- **The day of publication is not the day a text became law.** The source takes in new texts about once a week and names no act. Never write "in force since" with one of its days. For the first day, and for older cases, the user needs the act: say so in the answer.
- **"published others on ..., 4 days later":** a change often is law some days before the source has it. When another text follows within 60 days after the date, no words are shown. Look for the act, or ask the user to.
- Days before 22 September 2014, and before the oldest text of a section, are refused. 22 September 2014 is only the day on which the collection begins.
- Words that start or end on a known day stand in the text beforehand, marked "NB Effective June 30, 2030". Fazan shows those of the day and tells what it left out. A mark that waits for an event ("NB Repealed upon certain conditions"), or an end that has passed while the words are still printed, leaves the section open.
- "gone from the source since" gives a day of publication too. A section can stand under another number now: search for its words.
- The three letters: `PEN` Penal, `CPL` Criminal Procedure, `CVP` Civil Practice Law and Rules, `RPP` Real Property, `RPA` Real Property Actions, `GOB` General Obligations, `GBS` General Business, `LAB` Labor, `VAT` Vehicle and Traffic, `DOM` Domestic Relations, `EPT` Estates, Powers and Trusts, `CNS` the Constitution (`us-ny/CNS` + `A1S6` is article I, section 6). A usual citation works: `"N.Y. Real Prop. Law § 235-b"`, `"CPLR 3212"`. A wrong code gets the whole list.
- Search looks through today's text for all the words, those with them in the title first, and only in one law when it comes first: `fazan search --in us-ny RPP security deposit`.
- The Senate says that its service is not an official source itself: it passes on the database of the Legislative Bill Drafting Commission.
- The rules of agencies (NYCRR), the rules of court, and the laws of New York City are not read. For decisions of the state's courts: `fazan law courts text us-ny`.
