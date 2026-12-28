# Law of Gibraltar (gibraltarlaws.gov.gi)

Acts and subsidiary legislation in English, each as it stood on a day, from the site of the Government. Many acts have their versions from 1984.

```bash
fazan search --in gi "employment act"       # words of the title, or a number such as 1932-16
fazan compare gi/employment-act-9 64
fazan law gi text gi/crimes-act-2011-2856 --article "Schedule 4A" --as-of 20240601
```

- **The number** is the end of the address on the site: `gi/employment-act-9`. The whole address works too. The official number (`1932-16`, or `2005/106` for a regulation) stands behind the title in the search.
- **A provision** is `64`, `"s. 64"`, `"reg. 6B"` or `"Schedule 4A"`. In `64(2)` the 2 is a subsection, and the tool shows the whole section.
- **The texts are PDFs** and need `pdftotext` (poppler). The printed Gazette is the authentic text.

## What a comparison proves

Each PDF starts with a table: when the act started, and which act changed which sections on which day. The tool reads it.

- **The start of the act** comes from the table. The day of a version can be earlier: the site shows an act from the day it was published, also when it started a year later. `Not In Force` in the table means that no day is set yet.
- **Acts that start in stages:** each section has its own start. A table line that the tool does not understand blocks.
- **`text of the act since`** is the day of the version, and the words of the section can be older. The table does not list subsections that were taken out, so the tool never says since when a section has its words.
- **A change in the table without a version of that day** blocks the days from there to the next version. Read the act that made the change.
- **Older acts** have no text before the first version, often 31 December 1984: `CHECK`.
- **A repealed act:** the site says `REPEALED` and gives no day, so the days since its last version are not known. Look for the act that repealed it.
- **A section that the list at the start names and the text lacks** blocks: open the PDF.

## Rules on older cases

The tool opens the acts that changed the section in the last years and prints their sections on commencement and on older cases, such as "applies only in relation to offences committed on or after the day it comes into force".

## What it does not cover

- **Judgments**, bills and command papers. The site has them: open them there.
- **Footnotes** in the first table on the start for some cases only, such as houses built in some years. Look at the first page of the PDF.
- **Pictures and forms** in the schedules. Tables come as lines with `|`.
- **UK and EU law that applies in Gibraltar.**
