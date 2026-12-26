# US federal law: statutes (US Code) and regulations (eCFR)

**Not here: state law, court rulings, laws outside the Code, rules of courts.** The statutes of some states are in [us-states.md](us-states.md). A question often needs the statute, the regulation made under it and rulings: say in the answer what you did not look into.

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
- **"NOT IN THE TEXT":** an official table says that a newer law changed the section. Open the law named and quote the change from there.
- **"CHECK: part of these words may start after this date":** one law changed the section in steps. Read its notes under the rules.
- **"CHECK: the notes give no certain day":** the start depends on an event, such as a rule of an agency. Find that day yourself.
- **"no note says when these changes start":** the words are shown from the day the law was enacted, which is the general rule. Read the law when its start matters.
- **"no edition shows ...":** the section changed twice around that day. Read the laws named.
- **"amounts of money are adjusted":** the text prints old amounts. The notes name the document with those of each year.
- **"Transferred", "Renumbered":** the words live on under another number, which the notes name. **"Omitted"** does not mean repealed.
- **"court rulings are not shown here"** stands in every comparison.

## Rules and notes

- Under a section stand notes. Words of a law quoted there are law, and are shown under the rules: they say from when a change applies and to whom. What the editors wrote is marked as a note and cannot be quoted as law.
- Congress has enacted some titles themselves (5, 10, 11, 17, 18, 28 and others): their text is legal evidence. For the others the Statutes at Large count where they differ. The comparison says which.
- "In force since" is the last start of any change in the section, not of each sentence.

# Regulations

The Code of Federal Regulations, section by section, as it stood on each day since January 2017.

- **A provision** is `778.107`, `107` or `"appendix A"`. A paragraph such as `778.107(a)` gives the whole section. In tax regulations brackets can belong to the number: `"1.401(k)-1"`.
- In `fazan law us text`, a date in an address of ecfr.gov counts.

## What stops you, and why

- **"court rulings are not shown here"** stands in every comparison. eCFR goes on printing a rule that a court has struck down or suspended, sometimes for years, without a mark. Look for rulings on the section, or say that you did not, with the link of the open point.
- **"speaks of a court":** a later rule carries out or mentions a judgment. Read it before you rely on the words printed before it.
- **"cannot show":** the record begins on 2017-01-03. The comparison names the printed yearly edition for that year, which shows one day only.
- **"NOT IN THE TEXT":** eCFR does not put every temporary or emergency change into the words: it can only link to it. Open the rule named and quote the change from there.
- **"not in the text yet":** eCFR runs some days behind. A rule on the same part has started since: see whether it changes your section.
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
