# UK law (legislation.gov.uk)

Acts and instruments of the UK, Scotland, Wales and Northern Ireland, and the EU law the UK kept.

```bash
fazan search --uk consumer rights                 # gives numbers such as ukpga/2015/15
fazan compare ukpga/2015/15 9 "schedule 2 paragraph 1"
fazan law uk text ukpga/2015/15 --article 9 --as-of 20200131
```

- **The number** is the end of the address: `ukpga` UK acts, `asp` Scotland, `asc` and `anaw` Wales, `nia` Northern Ireland, `uksi` `ssi` `wsi` `nisr` instruments, `eur` kept EU regulations. Acts before 1963 count by the reign: `ukpga/Geo5/15-16/20`. A whole address works too, and a date in it counts.
- **A provision** is `21`, `"regulation 29"` or `"schedule 2 paragraph 1"`. A subsection gives the whole section.
- **Nations:** the heading says where the text applies. Housing, health, education and much else differ between England, Scotland, Wales and Northern Ireland: settle the nation first, then look for the act of that nation.

## What stops you, and why

- **`REPEALED FOR SOME CASES`:** the site goes on printing words that were repealed only for some cases or nations. The words look normal. Read the note and the rules, and say in the answer which case is yours.
- **"has not worked this change into its text yet":** the text of the site is behind. Open the act named and quote the change from there.
- **Savings:** the rules come from the notes of the editors, "(with Sch. 6 para. 3)", from the order that started a change, and from the provisions of a recent act about its own start. The first list has those that name your section or give a date; read the titles in the second list too.
- **`NOT YET IN FORCE`** with words under it: that text was passed but had not started.
- **`as first made`:** the site does not keep that instrument up to date. It lists changes only where its editors recorded them.
- **Kept EU law** (`eur/...`): for dates before 2021 compare the EU act as well (`fazan compare 32016R0679 17`).

## What it does not cover

- **Court rulings.** Official judgments are on Find Case Law (caselaw.nationalarchives.gov.uk). Its `robots.txt` refuses AI agents by name, so ask the user to open one and save it in `inbox/`. Say in the answer that rulings were not searched, if they were not.
- Guidance, forms and court rules that are not instruments: `gov.uk`, with `fazan sources get`.
- A definition elsewhere in the act, or a power that another act modifies: the notes marked `C` name such changes, but the text does not show them.
