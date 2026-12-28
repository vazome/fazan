# Irish law (Revised Acts and the Irish Statute Book)

About 600 acts, in English, with **today's text only**: those that the Law Reform Commission keeps up to date.

```bash
fazan search --in ie residential tenancies             # words of the title
fazan compare ie/2004/act/27 34
fazan law ie text ie/2004/act/27 --article 34
```

- **The number** is the year and the number of the act: `ie/2004/act/27` is No. 27 of 2004. An address on `irishstatutebook.ie` or `revisedacts.lawreform.ie` works too.
- **A provision** is `34`, `35A` or `"Sch. 1"`. A subsection gives the whole section.
- **The text is an administrative consolidation.** The act itself is the one that was passed.

## What a comparison proves

The notes under each section name the acts that changed it and the day each change started. The Statute Book has a table with the start of each section and every later change. The tool reads both, so today's words are proven back to the last change. Before it the answer is `NOT KNOWN`: the older words are not here.

- **"a change had started, and the text of the source does not hold it":** the Statute Book marks this change as not worked in yet. Read that act or instrument.
- **"has not been commenced":** the act was passed, but a minister has not started this provision. It is not in force.
- **Changes without a day of their start:** they were passed and wait for an order. See whether it has been made since.
- **The tables have a day.** They are brought up to date about once a month. The answer has to say up to which day the source was checked. More than 40 days behind, the comparison is `NOT KNOWN`.
- **Notes with a C** tell of other acts that limit or change how a section applies, while its words stay the same. A section can look unchanged and still not cover a case: read them.

## Rules on older cases

When a note says "subject to transitional provision in subs. (2)", the tool prints that subsection of the changing act, as it was passed. For the other changing acts of the last three years before the first date it names them: open them on `irishstatutebook.ie`.

## Older words

- The Commission lists PDFs of earlier revisions beside each act on `https://revisedacts.lawreform.ie/revacts/alpha`. The tool does not read them.
- The words as passed: `https://www.irishstatutebook.ie/eli/2004/act/27/enacted/en/html`.

## What it does not cover

- **Acts without a revised text.** The Statute Book has them only as they were passed. Do not quote such a text as today's law: look at its table of changes first.
- **Statutory instruments**, the Constitution, and acts from before 1922.
- **Judgments.** Say in the answer that they were not searched.
