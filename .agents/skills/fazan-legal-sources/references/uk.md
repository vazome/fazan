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

## Tribunal decisions and CMA cases (GOV.UK)

```bash
fazan law uk-tribunals search '"mobility activity"' --kind administrative-appeals --from 20230101 --to 20231231
fazan law uk-tribunals text "[2023] UKUT 104 (AAC)"     # or "[2024] EAT 140", 2401491/2024, or the address
```

- **Kinds:** `employment`, `employment-appeal`, `administrative-appeals` (benefits, special needs, information rights), `tax`, `asylum-support`, `property` (rents, leaseholds), `cma`. Most start in 2015 to 2017; only some older decisions are there.
- **Weight:** the Upper Tribunal and the Employment Appeal Tribunal bind the tribunals below them. An employment, asylum support or property tribunal binds nobody else: say so when you cite one. Nothing here tells whether a decision was appealed or overturned: say that too.
- **Several documents on one page** (judgment, reasons, remedy): the command lists them, choose with `--document N`.
- **The date:** GOV.UK sometimes gives a wrong day, or the day the decision was sent out. `decision_date` is empty when the document does not agree: read the date there.
- **Summaries** are not the decision. A summary that the Upper Tribunal itself sets apart is marked as a note and cannot be quoted. One at the start of an Employment Appeal Tribunal judgment gives a warning in `check`: quote the numbered paragraphs.
- **Tax** decisions are found by title, summary or citation, not by their full text or case number. **Asylum support** decisions are mostly scans: read the PDF with OCR.
- **A CMA case** is a file of an authority, not a judgment: cite it as a decision of the CMA, with the date in the document.
- **In a link**, write the citation without its square brackets, `[2023 UKUT 104 (AAC)](sources/...)`: `check` cannot read brackets inside a label.
- **People:** many decisions name private persons. Leave the names out where the answer does not need them.

## What it does not cover

- **Court judgments** (Supreme Court, Court of Appeal, High Court, Scotland, Northern Ireland), the immigration and lands chambers of the Upper Tribunal, and first-tier tax decisions. The official place for most is Find Case Law (caselaw.nationalarchives.gov.uk). Its `robots.txt` refuses AI crawlers by name, so no command and no hidden browser reads it. Its licence allows reading, searching and downloading judgments one at a time: open the judgment in a browser that the user sees ([blocked-pages.md](blocked-pages.md)) and store it with `fazan sources add FILE URL --via shared-browser --expect "[2019] UKSC 5"`. Never work through a list of results: that needs a licence. Without a browser, ask the user to save it in `inbox/`. Say in the answer which courts were not searched: a tribunal decision can rest on a judgment that you have not seen.
- Guidance, forms and court rules that are not instruments: `gov.uk`, with `fazan sources get`.
- A definition elsewhere in the act, or a power that another act modifies: the notes marked `C` name such changes, but the text does not show them.
