# Hong Kong law (Hong Kong e-Legislation, open data)

Ordinances and the laws made under them, in English, compared by date since 30 June 1997. **Not here: the Basic Law and other instruments, the ordinances that amend others.** Hong Kong decides much by case law: say in the answer what you did not look into.

```bash
fazan search --in hk employment                    # words of the English title
fazan compare hk/57 14 "Schedule 1"
fazan law hk text hk/486 --article 64 --as-of 20200101
```

- **The number** is the chapter number with `hk/` in front: Cap. 486 is `hk/486`, Cap. 485N is `hk/485N`. "Cap. 486" alone is not taken, since other countries number by chapter too. An address on elegislation.gov.hk works, with its day.
- **A provision** is `64`, `"Schedule 1"`, `"Schedule 1 section 4"` or, in the rules of the courts, `"Order 14"`. `64(2)` gives the whole section, and `"Order 14 rule 1"` the whole order.
- **Never open elegislation.gov.hk with a program:** it asks for a browser check. The addresses in the results are for the person. The PDF there is the verified copy.

## What stops you, and why

- **"do not hold the ordinances that amend others"** appears in every comparison. Such an ordinance can say that older cases keep the old words. The open point names it with its address. Ask the person to open it and look for transitional, savings and application provisions, or say that nobody did.
- **Rules that are printed** come from the law itself: many ordinances keep the transitional provisions of a change in a section or schedule at their end. If none is printed, that does not mean there is none.
- **"the editors of e-Legislation say ..."**: a note says to which cases or tax years a change applies. A note is not the law. It names the section to read.
- **"left out by the publisher as spent"**: the words were taken out of the print because they had done their work. That is no repeal. An older version can still have them.
- **"the data begin on 30 June 1997"**: nothing is known here of the days before.
- **"holds a notice and not the law"**: for some weeks after a new law was made, the data hold only a notice with its number in the Gazette.
- **"the law changed during that day"**: some changes started at an hour, not at midnight. Open the versions and take the hour of the case.
- **"a part of it was not in operation"** and **"the part of the law around it not"**: read the notes under the text to see which words had started.
- **"pencil mark"**: the publisher marks a few versions, and the data do not say why. A change may be missing from the text, so the comparison stays incomplete. Ask the person to look at the page.

## Reading the text

- `in force since` is the day of the version of that section. It can be the day of an editorial revision (`E.R.` in the notes) that changed no rule.
- The data are made anew about once a week. The result says of which day they are.
- A star before a word points to a note of the editors. Pictures and formulas stand as `[IMAGE: see the page]` and `[FORMULA: see the page]`, a raised figure as `^2`, a blank in a form as `___`.
- The Chinese text is equally authentic and is not shown. Where a word decides, ask the person to compare it.
- General rules on repealed provisions: section 23 of the Interpretation and General Clauses Ordinance, `hk/1`.

## Hong Kong courts

```bash
fazan law courts search hk '"adverse possession"'    # the first 10 results
fazan law courts text hk "[2024] HKCFA 1"                 # or DIS=267, the number that a search gives
```

- **Search with one phrase in quotes.** It is found as it stands, in this form only. Of words without quotes, one is enough for the site: `kite landlord` finds every judgment with one of the two.
- **Older judgments have no neutral citation:** find them by words, and open them with the `DIS=` number of the result.
- **Several judges can speak in one judgment.** The tool counts them. Quote the reasons of the majority, and name the judge. Words under "Separate opinion" are of a judge marked `(dissenting)`. When the text speaks of a dissent and marks nobody, a warning says so: read who agrees with whom.
- **"Has no page for this citation"** does not show that there is no such ruling. When the site finds no citation at all, the tool says that the site failed.
- The day is that of the judgment, not of the hearing or of reasons given later. Press summaries are left out.
- The site cannot be asked by days here. Reasons for verdict and for sentence stand in lists of their own that are not searched.
- **Use:** the Judiciary allows downloads for private study and research. Commercial use needs its permission.
