# Earlier revisions of Irish acts

The Law Reform Commission keeps the revisions that it replaced as PDF, for 453 acts and mostly from 2016 on. Each says up to which day it was updated.

```bash
fazan compare ie/1977/act/10 6                                       # uses them by itself for the dates of the case
fazan law ie text ie/1977/act/10 --article 6 --as-of 20190101        # the words of a day, when they are proven
fazan law ie revisions ie/1977/act/10                                # the list
fazan law ie text ie/1977/act/10 --article 6 --revision 20210729     # as one revision printed it
```

## What proves the words of a past day

- **The day of a revision:** its own words.
- **A day before a revision:** its words, back to the last change that its notes and the Statute Book name.
- **A day after a revision:** its words, when neither the Statute Book nor the notes of the next revision and of today's text name a change in between. These notes also tell of changes that later ones replaced.
- **When both the revision before and the one after prove the day,** their words must be the same.

A note under the words says which revision they come from, with its address. Read the PDF there before you quote words that decide the case.

## When it stays `NOT KNOWN`

- **"was changed, or can have been":** a change started in between, or the source gives no day for one. Read that act.
- **"does not name a change that had started":** the revision can have missed it. This happens: the revision of the Status of Children Act 1987 of 18 January 2016 still printed the old section 35(3). With `--revision` such words are shown with `CHECK`, and quoting them blocks.
- **"a table or a formula", "small type", "a picture":** the section is not read from the PDF, because its words could come out of order. Section 34 of the Residential Tenancies Act 2004 is one. Open the PDF.
- **Schedules** are not read from earlier revisions.
- **Before the first revision** only what its notes prove. Older words: the act as it was passed, with each change since.

The list sometimes names another day than the file. The day in the file counts, and the tool says so. `[¬]` in a word: the line ends there, and nothing tells whether the word has a hyphen. A very long act, such as the Companies Act 2014, takes some minutes.
