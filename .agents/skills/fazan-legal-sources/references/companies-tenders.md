# Companies with an LEI

**These are facts and no law.** Each command answers one question and saves one record.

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
