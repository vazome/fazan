# Notes for future passes

Small follow-ups and known edge cases left for later passes.

## Deadline checker (`fazan/doubts.py`)

- **Sentences that still block beside a right calculation:** "The deadline expires before 10 September 2026" (only the past, "expired before", is compared with the last day), and "The first day of the period is ..." when the rules start counting on a later working day. Say the last day itself.
- **Dates that can be read in two ways:** `9/10/2026` is shown with both days, and blocks as the last day beside a calculation. `9.10.2026` is always read with the day first. `9-10-2026` and `9/10/26` are not read as dates at all.
- **"del año 2025" in a law:** the check of an answer reads "7 de septiembre del año 2025". `dates_in` in `fazan/_law.py`, which looks for later dates in transitional rules, does not. A correction there changes comparisons of every country, so `EDITION` has to go up with it. On 27 December 2026 the BOE's search gave 8 laws with such a date in five months tried. Four of them were compared, on five sets of dates, with and without the correction: nothing changed. Make it when a law is found where it matters.

## Speaker and paragraph checks (`fazan/doubts.py`, `fazan/paragraphs.py`)

- **EU judgments:** a party's argument is found under its own heading only ("Arguments of the parties"). "The Commission submits that ..." among the reasons, as in most preliminary rulings, raises nothing. Neither does a national court that is called by its name ("the Landgericht Bochum considers"). Other languages than English, Spanish and French have only the general headings.
- **C-106/89 in Spanish:** CELLAR gives the Report for the Hearing under the number of the judgment. The check says so, the download does not.
- **Paragraph numbers:** Dutch numbers such as 4.2 and the legal grounds of the Spanish Constitutional Court, which start again at 1, are not compared.

## Audit, watch and find (`fazan/audit.py`, `fazan/watch.py`, `fazan/find.py`)

- **The sentence of the law on hard questions:** in the sealed test of 2 January 2027 `/fazan` was right on 22 of 24 hard questions and showed the deciding sentence on 15. Three of the eight it lacked were EU law. On the practice questions the reasons were a place without a source in Fazan, a site that was down, and right words from another official text than the one in the key.
- **Spanish judgments other than those of the Constitutional Court** cannot be looked up by number: CENDOJ allows no programs. The audit lists them as not checked.
- **`fazan find` covers Spain** and single EU acts. A full index of every wording, or vectors over it, would mean loading the whole BOE first. That is a decision for the owner, because Fazan promises never to harvest lists. Vectors added nothing to words written by a model: see [the test](research/measurements.md#search-by-meaning).
- **An amending act that is not worded as an order** ("the words X are replaced by Y") is listed by `watch` as one to read, without the words that change.

## Second-reader validator (`fazan/review.py`)

- **A bad verdict in a long cell:** "wrong about the day on which the act came into force", without a colon or a comma behind "wrong" and with more than six words, is taken for a sentence of the answer. Without an `[Rn]` number it is not counted.
- **Other words for a bad verdict** (`_SYNONYM`) are found at the start of a cell or a line, and in English only.

## PDFs (`fazan/pdfium.py`)

- **Headings with spaced letters:** without `pdftotext`, "S ubsection" becomes one word only when its gap is no wider than those between the letters of the same line, and the word stands elsewhere in the document while one of the pieces does not. The other cases stay in pieces, so a right quotation of them is blocked: in tightly set text "of" and "the" can stand as close.
- **Text side by side in one row:** without `pdftotext`, a page is doubted when such text stands in two rows, or comes between a line and the line under it. A single row with nothing under it gives no warning, and its two halves can be quoted as one sentence.
- **Open places `[¬]`:** a hyphen after `re`, `co`, `pre`, `pro`, `ex`, `over`, `under` or `extra` always stays open, also in "re[¬]gulation", where a reader has no doubt. The quotation passes, with a warning that is not needed.
- **A range cut at the end of a column:** "10-" and "20" in the next column stay apart ("10- 20"), so a right quotation of the range is blocked. This has to stay: the number that comes next can belong to a note or a table, and "10-2012" would then be printed as if it stood there. Quote the words before or after it.
- **The sign `[¬]`:** the checker knows it by its look. It does not look up whether the text came from a PDF.

## Maintenance and live checks

- **Lettered points in PDFs:** `pdftotext` can move the last word of point (a) in front of it, seen in the UN decision CRC/C/88/D/104/2019. A right quotation across that line is then refused. `pdftotext -raw` reads this file well: compare both ways on many PDFs before a change.
- **Search in constitutional courts (`const_courts.py`):** one page of results only. Portugal shows 10 and names no day. France cannot be asked by days and lists comments beside decisions, so few of its results are decisions. Its other pages stand behind an address that `robots.txt` closes.
- **Changes in force that a text lacks:** a comparison is `incomplete` when such a change touches the provision, or can. Where a source cannot tell this of any law, the point stays open beside `same`, because every comparison would be "not known" otherwise. These are left:
  - Czechia: new acts on "some laws" that are not loaded yet. On 27 December 2026 the same two stood beside each of 15 laws looked at.
  - US states: the code of a state is worked in up to a day some weeks or months back (`stale` in `us_states.py`). Canada: the files are some weeks late (`LIMITS` in `ca.py`).
  - Luxembourg: a changing act that does not name the article, and one without a date.
  - The Netherlands: a later law that counts from an earlier day. The words of the two days differ then, so the result is `choose`.
- **Austria, new gazettes:** which provision a gazette changes is read from its instructions (`_touches` in `at.py`). One that names a chapter only counts for every provision.
- **Belgium, two laws of one day:** when two laws were made and published on the same days, Justel's search does not say which one is meant, so the start of the change is not read and the comparison is `incomplete`.
- **Starts that a source does not tell** (28 December 2026):
  - Western Australia: the COVID tenancies act of 2020 is shown as in force from 30 March, though its sections 1 and 2 date from 23 April. The page does not say that the start was set back.
  - Denmark: an edition that holds a change whose start a minister sets later is told only when a note says so.
  - Tasmania: when the first text of an act is more than two years old, a start that is not proven is an open point and does not block.
  - Georgia: a chapter with a start of its own is an open point, because the page does not tie articles to chapters.
- **South Dakota's rules of agencies:** dated histories as JSON, looked at once. The best next state for regulations after Iowa.
- **Marks of a new source:** `passages.heading()` blocks an unknown mark in the brackets, but not one written into the name of the provision. Look at this when a country is added.
- **Law finder (`fazan sources find COUNTRY --law`):** it reads the commit messages of the legalize project, so a change of their format breaks it. Finland, Estonia and Poland were left out because main acts were missing there on 25 December 2026.
- **Trademark registers (`fazan law trademark`):** `eu` and `tmview` have run only against EUIPO's sandbox (`python -m tests.euipo_sandbox`), and `es` not at all. Compare the first live result of each with that office's web page. INPI sends 200 marks at once; for a name with more, the next ones (`position`) are not asked for, and the list says that it is not complete.
- **GitHub polish:** verify the clickable SVG links in `README.md` (`dates.svg`, `quote.svg`) on GitHub and upload `assets/social.png` as the repository social preview image in GitHub settings.
- **Florida acts, a list that names sections:** `pdftotext` puts the number of a list item on a line of its own. "6. Section 627.7283." in ch. 2023-15 is then read as a section 627.7283 of the act, and words of the statute are printed among its rules. Without `pdftotext` this does not happen.
