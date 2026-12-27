# Notes for future passes

Small follow-ups and known edge cases left for later passes.

## Deadline checker (`fazan/doubts.py`)

- **Lowercase "may" after a number:** phrases like `"The deadline under Article 5 may be extended"` currently parse `"5 may"` as a yearless date and can emit an extra-date warning beside a linked deadline record (no false block). Require a capital `May` for yearless dates or skip numbers preceded by `Article`, `Section`, or `Art.`.
- **Unusual year phrasing and invalid calendar dates:** `"7 September of 2025"` and `"7 de septiembre del año 2025"` are currently read without the year; an impossible yearless date such as `"29 February"` in a non-leap year is skipped rather than flagged.
- **Safe-failing false blocks on edge sentences:** `"The deadline expired before 10 September 2026"`, `"You met the deadline because your notice was 1 September 2026"`, and `"The first day of the withdrawal period is 25 August 2026"` currently block beside a linked deadline record and need rewording.

## Second-reader validator (`fazan/review.py`)

- **Supported table cells with notes:** `| R1 | … | supported (Art. 9) |` and a supported row whose note column starts with `"no source problem"` can false-block.
- **Additional summary formats:** `**Summary**: …`, `### Summary:`, and `Summary — …` can false-block when `Part 3` says `None identified.`.
- **Unnumbered synonym cells:** table cells using `"not supported"` or `"incorrect"` without an `[Rn]` ID are ignored if the summary line claims zero problems.

## PDFs (`fazan/pdfium.py`)

- **Headings with spaced letters:** PDFium reads a heading such as `S e c t i o n` in pieces ("S ubsection"), so a right quotation of it is blocked. This is only without `pdftotext`.
- **Footnote numbers:** PDFium puts the number of a footnote and its first word together (`101Employees`), so a quotation that starts there is blocked. This is only without `pdftotext`.
- **Text side by side in one row:** without `pdftotext`, a page is doubted when such text stands in two rows, or comes between a line and the line under it. A single row with nothing under it gives no warning, and its two halves can be quoted as one sentence.
- **Open places `[¬]`:** a hyphen after `re`, `co`, `pre`, `pro`, `ex`, `over`, `under` or `extra` always stays open, also in "re[¬]gulation", where a reader has no doubt. The quotation passes, with a warning that is not needed.
- **A range cut at the end of a column:** "10-" and "20" in the next column stay apart ("10- 20"), so a right quotation of the range is blocked.
- **The sign `[¬]`:** the checker knows it by its look. It does not look up whether the text came from a PDF.

## Maintenance and live checks

- **EU acts under a BOE number:** `DOUE-L-…` numbers are recognised as Spanish law. Their EU number (CELEX) is the one to use.
- **Changes in force that a text lacks:** the UK comparison is `incomplete` then. Austria, Belgium, Czechia and Finland (`at.py`, `be.py`, `cz.py`, `fi.py`) still list such a change as an open point beside `same`. For Austria the source does not tell whether the change touches the provision asked for, and for Belgium not always whether it has begun.
- **Marks of a new source:** `passages.heading()` blocks an unknown mark in the brackets, but not one written into the name of the provision. Look at this when a country is added.
- **Law finder (`fazan sources find COUNTRY --law`):** it reads the commit messages of the legalize project, so a change of their format breaks it. Finland, Estonia and Poland were left out because main acts were missing there on 25 December 2026.
- **Trademark registers (`fazan law trademark`):** `--office euipo`, `oepm`, `uspto`, and `inpi` have not been run against live offices with real credentials yet. Compare the first live result from each office against that office's web page.
- **GitHub polish:** verify the clickable SVG links in `README.md` (`dates.svg`, `quote.svg`) on GitHub and upload `assets/social.png` as the repository social preview image in GitHub settings.
- **Florida acts, a list that names sections:** `pdftotext` puts the number of a list item on a line of its own. "6. Section 627.7283." in ch. 2023-15 is then read as a section 627.7283 of the act, and words of the statute are printed among its rules. Without `pdftotext` this does not happen.
