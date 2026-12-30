# Irish law (Revised Acts and the Irish Statute Book)

About 600 acts, in English: those that the Law Reform Commission keeps up to date. **Today's text**, and for sections also **earlier revisions**, mostly from 2016 on ([ie-revisions.md](ie-revisions.md)).

```bash
fazan search --in ie residential tenancies             # words of the title
fazan compare ie/2004/act/27 34
fazan law ie text ie/2004/act/27 --article 34
```

- **The number** is the year and the number of the act: `ie/2004/act/27` is No. 27 of 2004. An address on `irishstatutebook.ie` or `revisedacts.lawreform.ie` works too.
- **A provision** is `34`, `35A` or `"Sch. 1"`. A subsection gives the whole section.
- **The text is an administrative consolidation.** The act itself is the one that was passed.

## What a comparison proves

The notes under each section name the acts that changed it and the day each change started. The Statute Book has a table with the start of each section and every later change. The tool reads both, so today's words are proven back to the last change. For a day before it the tool looks into the earlier revisions. What they do not prove is `NOT KNOWN`, with the reason.

- **"a change had started, and the text of the source does not hold it":** the Statute Book marks this change as not worked in yet. Read that act or instrument.
- **"has not been commenced":** the act was passed, but a minister has not started this provision. It is not in force.
- **Changes without a day of their start:** they were passed and wait for an order. See whether it has been made since.
- **The tables have a day.** They are brought up to date about once a month. The answer has to say up to which day the source was checked. More than 40 days behind, the comparison is `NOT KNOWN`.
- **Notes with a C** tell of other acts that limit or change how a section applies, while its words stay the same. A section can look unchanged and still not cover a case: read them.

## Rules on older cases

When a note says "subject to transitional provision in subs. (2)", the tool prints that subsection of the changing act, as it was passed. For the other changing acts of the last three years before the first date it names them: open them on `irishstatutebook.ie`.

## Older words

- Earlier revisions: `fazan law ie revisions ie/1977/act/10`, then `text ... --revision 20210729`. See [ie-revisions.md](ie-revisions.md).
- The words as passed: `https://www.irishstatutebook.ie/eli/2004/act/27/enacted/en/html`.

## What it does not cover

- **Acts without a revised text.** The Statute Book has them only as they were passed. Do not quote such a text as today's law: look at its table of changes first.
- **Statutory instruments**, the Constitution, and acts from before 1922.
- **Judgments** are not part of a comparison of laws. Search for them as below, or say in the answer that they were not searched.

## Judgments

```bash
fazan law courts search ie '"promissory estoppel"' --from 20200101   # the first 20 at most
fazan law courts text ie "[2021] IESC 12"               # or the address of its page
fazan law courts text ie "[2025] IESC 24 Woulfe J."     # one of several judgments
```

The Supreme Court, the Court of Appeal and the High Court, from about 2001, and some decisions of other courts. The text comes from the PDF; day, court, judges and status from the page of the Courts Service. Not every decision is there.

- **"has 3 judgments":** each judge can write one under the same citation. The tool lists them with the judges who agreed, and you choose. Read them all before you say what the court held.
- **"Dissent or disagreement" and "Judgment of one judge of several":** such a heading stands at the top when the judgment parts from the others, or when the page shows no majority for it. The site often leaves a dissent without a mark. Name the judge in the answer, and say when it is a dissent.
- **A single judgment of the Supreme Court or the Court of Appeal:** the page mostly does not say who agreed. The end of the text can.
- **Appeals:** the site marks none. The tool looks for the record number and names later decisions with it, and it misses some: a later court can use another number. Search by the names of the parties too, and tell the user what you could not see.
- **Status "Unapproved", redacted, revised or corrected:** the tool prints a warning. Say it in the answer.
- **The parties and the court below:** their words stand in the judgment, often in long quotations without a heading. Read around the words you quote.
- **Determinations (`IESCDET`)** decide only whether the Supreme Court will hear an appeal.
- **Not read:** the summaries for the press, papers under "Other documents", judgments that exist only as a scan or a Word file.
- **When the site refuses programs,** stop: the Courts Service keeps the right to block them. Ask the user to open the page.
