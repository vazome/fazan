# US federal regulations (eCFR)

The Code of Federal Regulations, section by section, as it stood on each day since January 2017. **Not here: statutes (the US Code), state law, court rulings.** Most questions need at least one of these too: say in the answer what you did not look into.

```bash
fazan search --in us overtime compensation         # gives numbers such as us/29/778
fazan compare us/29/778 778.107 778.113
fazan law us text us/29/778 --article 778.107 --as-of 20200131
```

- **The number** is title and part: `us/29/778` is 29 CFR part 778. `"29 CFR 778.107"` and an address on www.ecfr.gov work too. In `fazan law us text`, a date in the address counts.
- **A provision** is `778.107`, `107` or `"appendix A"`. A paragraph such as `778.107(a)` gives the whole section. In tax regulations brackets can belong to the number: `"1.401(k)-1"`.
- **Search** puts parts with your words in their title first, then parts whose sections have them.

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
