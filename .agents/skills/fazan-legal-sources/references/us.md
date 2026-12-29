# US federal law: statutes (US Code) and regulations (eCFR)

**Not here: state law, court rulings (for federal courts, immigration appeals and the courts of five states see the end of this page), laws outside the Code, rules of courts.** The statutes of some states are in [us-states.md](us-states.md). A question often needs the statute, the regulation made under it and rulings: say in the answer what you did not look into.

```bash
fazan search --in us gun control act              # an act by its popular name, with the sections beside it
fazan compare us/usc/18/922                       # statutes: title and section
fazan search --in us overtime compensation        # regulations, such as us/29/778
fazan compare us/29/778 778.107 778.113
fazan law us text us/usc/18/922 --as-of 20200131
fazan law us text us/29/778 --article 778.107 --as-of 20200131
```

- **`us/usc/18/922`** is 18 U.S.C. 922, a statute. **`us/29/778`** is 29 CFR part 778, a regulation. `"18 U.S.C. 922"`, `"29 CFR 778.107"` and the addresses of uscode.house.gov, govinfo.gov and ecfr.gov work too.
- **Search** knows acts by their popular name ("Privacy Act") and shows the first act with the sections of its chapter. It does not search the words of the statutes. After that come parts of the regulations.

# Statutes

Today's text is that of uscode.house.gov, which names the last public law in it. For earlier days the tool reads the yearly editions on govinfo.gov (since 1994) and the history under the section, which dates every change. An edition is used for a day only when it shows each change that had started by then, and none that started later.

## What stops you, and why

- **"laws signed after ... are not in the text":** the site runs some days behind. Look on congress.gov for a newer law, or say that you did not, with the link of the open point. `fazan law us text` for these days is blocked in `check`: use `fazan compare`, or `--as-of` the day named.
- **"NOT IN THE TEXT":** an official table says that a newer law changed the section. Open the law named and quote the change from there. `compare` is `incomplete` then.
- **"CHECK: part of these words may start after this date":** one law changed the section in steps. Read its notes under the rules.
- **"CHECK: the notes give no certain day":** the start depends on an event, such as a rule of an agency. Find that day yourself.
- **"no note says when these changes start":** the words are shown from the day the law was enacted, which is the general rule. Read the law when its start matters.
- **"no edition shows ...":** the section changed twice around that day. Read the laws named.
- **"amounts of money are adjusted":** the text prints old amounts. The notes name the document with those of each year.
- **"Transferred", "Renumbered":** the words live on under another number, which the notes name. **"Omitted"** does not mean repealed.
- **"court rulings are not shown here"** appears in every comparison.

## Rules and notes

- Under a section stand notes. Words of a law quoted there are law, and are shown under the rules: they say from when a change applies and to whom. What the editors wrote is marked as a note and cannot be quoted as law.
- Congress has enacted some titles themselves (5, 10, 11, 17, 18, 28 and others): their text is legal evidence. For the others the Statutes at Large count where they differ. The comparison says which.
- "In force since" is the last start of any change in the section, not of each sentence.

# Regulations

The Code of Federal Regulations, section by section, as it stood on each day since January 2017.

- **A provision** is `778.107`, `107` or `"appendix A"`. A paragraph such as `778.107(a)` gives the whole section. In tax regulations brackets can belong to the number: `"1.401(k)-1"`.
- In `fazan law us text`, a date in an address of ecfr.gov counts.

## What stops you, and why

- **"court rulings are not shown here"** appears in every comparison. eCFR goes on printing a rule that a court has struck down or suspended, sometimes for years, without a mark. Look for rulings on the section, or say that you did not, with the link of the open point.
- **"speaks of a court":** a later rule carries out or mentions a judgment. Read it before you rely on the words printed before it.
- **"cannot show":** the record begins on 2017-01-03. The comparison names the printed yearly edition for that year, which shows one day only.
- **"NOT IN THE TEXT":** eCFR does not put every temporary or emergency change into the words: it can only link to it. Open the rule named and quote the change from there.
- **"not in the text yet":** eCFR runs some days behind. A rule on the same part has started since: see whether it changes your section. `compare` is `incomplete` until you know.
- **"no rule in the Federal Register could be tied to it":** read the history at the end of the section and open the rules it names.

## Which date counts

- The rules shown are the DATES of the documents in the Federal Register: the start, and often a later day to comply. Some name the section in its history; one tied "by its day alone" may have changed another section of the part. Its summary is a note and not law.
- An answer on who is covered can stand deeper in that document, or in the section itself ("applies to plan years beginning ..."). Open it when the DATES do not settle your case.
- `in force since` is the day the change took effect. For words older than the record it says 2017-01-03, and a note tells so.

## Reading the text

- A raised figure is written `^2`. Formulas and pictures are not in the text: `[IMAGE ...: see the page]`.
- eCFR is official but not the legal edition: that is the printed CFR and the Federal Register on govinfo.gov.

# US documents as published (Federal Register, public laws)

`fazan law us-docs` reads one document with one text. None shows today's law.

```bash
fazan law us-docs search "noise standard" --type rule --part 29/1910 --from 20200101
fazan law us-docs text "89 FR 48446"                  # or 2024-12375, "EO 14067", "Proclamation 9844"
fazan law us-docs text "Pub. L. 118-2" --section 3    # or "78 Stat. 241"
```

- **Search** goes through the Federal Register since 1994: words, `--type rule|proposed|notice|presidential`, days of publication, agency, part of the CFR. Public laws are read by number only: the notes in the US Code and in the CFR name them.
- **Several documents can stand on one page.** The command then lists them: ask again with the number.
- **"94-290" alone** can be a law or a document: write `Pub. L.` or `FR Doc.` before it.

## What a Federal Register text tells

- **Look at the later documents** in the head of the file: those that name this one, belong to the same rulemaking, or correct, delay or withdraw something in the same part of the CFR. "SPEAKS OF A COURT" means that one may carry out a ruling: read it first.
- **Court rulings are not shown.** A rule that a court struck down stands there as if valid. "None found" does not show that there is no ruling.
- **Only the part `rule` is the rule.** Before it, the summary and the preamble (SUPPLEMENTARY INFORMATION) are the agency's explanation. `check` warns when the answer does not say so.
- **Proposed rules and notices are not rules.** Write "the agency proposed", never "the law says".
- **`REVOKED`** comes from the source, for documents of the president only.
- **The days differ:** published, effective, to comply or apply, signed, filed. "Not given" means that the source names none. A rule can start in steps: read the DATES as printed.
- The pages of federalregister.gov ask programs for a human check. Give the user the PDF address that the file names: that PDF is the legal edition.

## Public laws and the Statutes at Large

- **As passed, never as it is now.** Use it for what an act said on its day, and for the sections that say when it starts and to which cases it applies: the head of the file names them. Take today's wording from the US Code.
- Words in quotation marks inside an act are those it puts into another act.
- Texts begin with the 104th Congress (1995). For an older law give its page: "78 Stat. 241".
- **Volumes up to 116 (2002) are scans** with reading errors: compare each quotation with the page of the PDF.
- Some acts use one section number in several divisions: `--section` then prints them all. Name the division.

# US federal courts

## Supreme Court

```bash
fazan law us-courts text "576 U.S. 644"     # also a page inside the case, or an address on govinfo.gov or supremecourt.gov
fazan law us-courts text 22-451             # docket number, for cases since October 2018
fazan law us-courts search "loper bright"
```

- **What there is:** volumes 2 to 587 of the United States Reports (1791 to 2018) from GovInfo, and the cases since October 2018 from supremecourt.gov. The newest cases have no page yet: ask with the docket number.
- **Not here:** order lists, briefs, and denials of certiorari without an opinion. No list, and no hit, does not show that there is no decision.
- **"NOT KNOWN: ... reversed, vacated or overruled"** appears in every result. No official source tells it. Say it in the answer, and send the reader to a citator or a law library.
- **Whose words:** each opinion stands under a heading with its author. The syllabus is written by the Reporter of Decisions and is no part of the opinion: never quote it as the Court. `check` warns when an answer gives the Court words from a dissent, a concurrence, a plurality or the syllabus. "Two opinions on one page" and "Speaker not told" mean that you have to look in the PDF.
- **`print`** tells which print was saved. A slip opinion and a preliminary print can still be corrected: name the print and the day you read it.
- **`decision_date`** is the day the case itself prints. The data of GovInfo is sometimes wrong, and the year in its titles is that of the term. Empty means that no day could be read: look in the PDF.
- **"read by a machine":** volumes up to about 1990 are pictures with words read by a program. Compare every quotation with the PDF.
- **Pin cites:** the list at the end of the text says where each printed page begins.

## Lower federal courts

```bash
fazan law us-courts text "ca7 20-1411"                    # court and docket number, no key needed
fazan law us-courts text "N.D. Cal. 5:22-cv-08861"         # a district court: the office (5:) belongs to the number
fazan law us-courts search "geofence warrant" --court ca4 --from 20230101    # needs a key
```

- **Words of the search:** all of them must be there. `or`, `and` and `not` are commands, also in small letters; put a phrase in quotation marks. At most 50 are shown and there is no second page: narrow the search with `--court`, `--from` and `--to`.
- **What there is:** papers that the courts of appeals, 75 of the 94 district courts, bankruptcy courts, the Court of Federal Claims, the Court of International Trade and the panel on multidistrict litigation gave to GovInfo, for most from about 2004 on. It is a part, never the whole.
- **Nothing from 19 district courts,** among them S.D.N.Y. and C.D. Cal., and nothing from the Tax Court or state courts. The message of an empty search names them all: say in the answer that the search could not see these courts.
- **The key** is free and belongs to the user: `GOVINFO_API_KEY`, from https://api.data.gov/signup/. Never ask for it in the chat. Without it, find the docket number elsewhere and read the decision by it.
- **No reporter citations:** "15 F.4th 200" finds nothing here. Use the docket number.
- **One docket, many papers:** all are listed, and you choose by day and docket entry. That entry is a note of the clerk: never quote it. A later paper can amend or replace an earlier one, and the result tells of later ones.
- **Whose words:** the line "KITE, Circuit Judge, dissenting:" begins a part of its own. When a paper holds a dissent that could not be placed, everything stands under "Speaker not told by the print", and you have to look in the PDF.
- **`publication`** repeats what the paper says about its use ("not for publication", "nonprecedential"): tell it in the answer.
- **`doubts`** can tell of a later step written on the paper ("VACATED BY ..."). When it is silent, that shows nothing: "NOT KNOWN" stands there too.

## Immigration appeals

```bash
fazan law courts search us-bia '"notice to appear"'      # names and summaries of the newest eight volumes
fazan law courts text us-bia "24 I&N Dec. 824"            # a decision by its first page
```

- **What there is:** precedent decisions of the Board of Immigration Appeals (BIA) and of the Attorney General, from volume 10 on. Unpublished decisions and those of immigration judges are not there.
- **Was it overruled?** The tool reads what the lists of the Justice Department say of the decision, in its own entry and in later ones, and prints it. `check` repeats it. A decision can be overruled and restored years later: read each step, and tell the last one.
- **When the lists are silent, that shows nothing.** They do not tell what the courts of appeals did. A court can reject a decision for the states of its own circuit only: look for the circuit of the case (`fazan law us-courts`), and say in the answer what you did not look into.
- **Headnotes** are saved as a note. Quote the decision itself.
- **Dissents and concurring opinions** stand under "Separate opinion". Name the member.
- **Volumes 10 to 20 are scans** with wrong letters: compare each quotation with the PDF. When the day cannot be read, nothing is saved, and a person has to look.

## New York courts

`fazan law courts text us-ny "2020 NY Slip Op 00999"` reads one decision of the New York State courts, from the end of 2003 on. It takes the slip opinion number or the address of the page.

- **No search.** The search of the site asks for a person. Ask the user to search at https://www.nycourts.gov/reporter/ and to give you the number. A citation such as "35 NY3d 1" is not enough.
- **Numbers 30000 to 39999** are mostly trial court decisions that exist only as a scanned PDF. Fazan does not read them, and "no page" does not show that there is no decision.
- **"(U)"** after the number means that the opinion is uncorrected and will not be printed in the Official Reports. The command warns of it: say so when you quote one.
- **Dissents and concurring opinions** get a heading of their own, and `fazan check` warns when a quotation comes from one. When the text speaks of one and the command did not find where it begins, it says so: read whose words you quote. The notes at the end of the page belong to all the opinions together and stand under "Speaker not marked": look for the number of the note in the text.
- **Pages.** The marks for the pages of the printed reports are left out of the text. For a pin cite, look at the page itself.
- **Later history.** Nothing here tells whether a higher court reversed the decision. Say that this was not checked.

## Courts of Illinois, South Dakota, Maine and Washington State

```bash
fazan law courts text us-il "2019 IL 123186"              # also "2019 IL App (1st) 181594"; an order under Rule 23 ends in -U
fazan law courts search us-il "retaining wall" --from 20190101 --to 20191231
fazan law courts text us-sd "2009 S.D. 41"
fazan law courts search us-sd "revenue"
fazan law courts text us-me "2024 ME 10"
fazan law courts text us-wa 101576-3
fazan law courts search us-wa "<name>" --from 20230101 --to 20241231
```

| Code | Which courts | From | Search |
|---|---|---|---|
| `us-il` | Supreme Court and Appellate Court | 2011, when these numbers began | one phrase, in the name or the text; days too |
| `us-sd` | Supreme Court | 2006 | words of the name of the case; no days |
| `us-me` | Supreme Judicial Court | 2019 | none: ask the user to look at the list of the court |
| `us-wa` | Supreme Court and Court of Appeals | 2013 | words of the name of the case, published opinions only, three years at most; this year when you name no days |

- **Later history.** No site here tells whether a decision was later reversed or overruled. Say that this was not checked.
- **Slip opinions.** `state_of_text` says which state of the text you have. In Illinois only "Final" is settled. South Dakota and Washington put slip opinions on their sites, and the printed reports are official. In Washington the first page can say that the opinion "has since been revised": the words of the official report can differ.
- **No precedent.** Orders under Rule 23 in Illinois and unpublished opinions of the Washington Court of Appeals may be cited only in some cases. The command warns: say so in the answer.
- **An order before the opinion.** Washington prints a later order that amends an opinion before it. Read what it changes before you quote.
- **Whose words.** Each opinion stands under a heading with the name of its judge, and what stands before the first opinion (names, counsel, summary) has a heading too. When the command could not tell where a dissent begins, the heading is "Speaker not told by the print": look at the PDF.
- **Counsel.** Maine and some Illinois opinions print the names of counsel at the end, under the heading of the last opinion.
- **Other states.** For old cases see [us-cases.md](us-cases.md). The sites of many state courts refuse programs, and the terms of California, Delaware and Hawaii keep them out: the user can open those in a browser.
