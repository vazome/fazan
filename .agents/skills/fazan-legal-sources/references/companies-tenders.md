# Companies with an LEI, and public tenders in the EU

**These are facts and no law.** Each command answers one question and saves one record.

## Companies: the Global LEI Index

```bash
fazan law lei search "banco popular" --country ES
fazan law lei text 80H66LPTVDLM0P28XF25
```

The [Global LEI Index](https://search.gleif.org/) of GLEIF holds companies, funds and other bodies that have an LEI, a number of 20 letters and digits that banks ask for. The record has the legal and former names, the register and the number there, both addresses, the status, a successor, and the parent companies.

- **"Not found" proves nothing.** Most small companies have no LEI. For a legal question, such as who may sign or whether a company exists, ask the national register that the record names.
- **Names alike:** the search lists them and chooses none. Compare the country and the register number with the papers of the case. All words have to stand in the name, with their accents: `loreal` does not find `L'Oréal`. Former names count too.
- **`LAPSED`** means that nobody renewed the number. The company can be alive, and its data old. The status of the company is `entity status`.
- **`INACTIVE`:** the events say why (`MERGERS_AND_ACQUISITIONS`, `DISSOLUTION`, `LIQUIDATION`), and `successor` who took over, where it was reported.
- **It is today's record.** Do not use it for the name, address or parent on a past date.
- **Times are in UTC.** `2018-09-27T22:00:00Z` is midnight of 28 September in Spain: take the day from the national register.
- **A parent** is who draws up the consolidated accounts, as the company reported it. It is no proof of ownership. Without one, the record gives a reason, such as `NATURAL_PERSONS`.
- Some records are of a business of one person. Use no more of them than the question needs.

To quote, take a whole line: "entity status: ACTIVE". `check` repeats that a registration has lapsed or that an entity has ended: tell the reader.

## Tenders: TED

```bash
fazan law ted search "limpieza viaria" --country ES --from 2025-06-01 --to 2025-06-30
fazan law ted search --buyer "Dublin City Council" --kind award --cpv 72000000
fazan law ted text 750660-2023
```

[TED](https://ted.europa.eu/) publishes the notices of public contracts that have to be known in the whole EU. `text` saves the main fields of one notice, and lists the other notices of the same procedure with their deadlines.

- **"Not found" proves nothing.** Most tenders below the EU thresholds are only in the national portal of the country.
- **Look for the later notice.** `changed_by` names later notices that change or cancel one of the procedure, and `check` repeats them. Example: 750660-2023 gives 12 March 2024 as the deadline, and 126765-2024 moved it to 26 March.
- **Old notices** (before eForms, until 2022 to 2023) come with few fields and a title that TED made. Their text, and which notice an old correction corrects, are only on the official page. From the older notice the later one is found.
- **Deadlines:** the hour of an old notice is local time, and the offset beside it is that of Luxembourg, also for Irish or Finnish buyers. In newer notices the offset is the one the buyer gave. Check the hour in the tender documents before anybody relies on it.
- **Several lots:** values stand in the order TED gives them, which does not show the lot. Open the official page for that.
- **Search words** in the language of the buyer. `--cpv 9061` finds everything below 90610000.
- **Language:** the file has the language the notice was written in (`text_language`). `--lang` picks another one of a notice written in several.
- **Persons:** contact persons and winners are not printed. The official page names the winner. A name in the running text can still stand there: leave it out of the answer.
- **The website** asks programs for a human check, so Fazan reads only TED's search service. For the full text, open the official page in a browser that the user sees.

To quote, take a whole line, such as "deadline for tenders: 2024-03-26 12:00 (UTC+02:00)".
