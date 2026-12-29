# Records of US cities and states (open data on Socrata)

What an authority has on record: violations of a building, licences, hearings, evictions. **These are facts and no law.** For the rule itself, look at the code of the city or state.

```bash
fazan law us-data search "building violations" --portal data.cityofnewyork.us
fazan law us-data show 3h2n-5cm9 --portal data.cityofnewyork.us
fazan law us-data rows 3h2n-5cm9 --portal data.cityofnewyork.us --where bin=1234567
```

- **Portals:** addresses that end in `.gov`, such as `data.ny.gov` and `data.texas.gov`, and those of New York City, Chicago, Los Angeles, San Francisco and Kansas City. Only portals that run on Socrata answer. California's `data.ca.gov` does not.
- **Ask for a building, a case, a licence or a day.** Sets can hold names and addresses. Do not use this to look up private people, and put no more rows in an answer than it needs.

## Asking well

- **Read `show` first.** It gives the columns and their meaning, where the set states one. Codes are often explained only in a file on the page of the set: ask the user to open it.
- **The value has to be exact.** `KITE ST` does not find `KITE STREET`, and an address can be written in several ways. A number of the building or the case is safer. Look at one row to see how the set writes things.
- **A date** is `YYYY-MM-DD` and gives that whole day. Some sets keep dates as text, such as `19880825`: `show` gives the type.
- **Several `--where`** all have to fit. At most 200 rows are printed, and the file says how many there are. If there are more, add a condition; a count of the printed rows is not the total.

## What the answer may say

- **"None found" is not "nothing happened".** The set can write the value in another way, start later or miss a record. Give the question with it, as the file does.
- **It is the set of one day.** There are no earlier versions. Say when it was asked and when the set was last updated. An old record can have been changed since.
- **`licence: not stated`** does not mean that the set is free to publish.
- **`official: false`:** a user of the portal made the set, not the authority. `check` blocks it.
- **A map, a file or a link** has no rows to ask for. The command says so, and names the table behind a map when there is one.

## Quoting a row

Each field has its own line, `column: value`, as the source writes it. Quote from the number of the record on, so that the words can belong to one row only: "notice_number: 501 building: K-77 status: CLOSED". `[...]` can skip fields of the same row, with at least 20 characters on each side.

- `check` blocks a value from another row, a changed digit, and a value cut off inside (`12` for `12.50`).
- It cannot see that you stopped after the first words of a longer value, or that the same field appears in several rows. Quote a status to its end.
- `[no value]` means that the row has nothing in that field.
