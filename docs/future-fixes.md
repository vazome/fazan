# Notes for future passes

Small follow-ups and known edge cases left for later passes.

## Deadline checker (`fazan/doubts.py`)

- **Lowercase "may" after a number:** phrases like `"The deadline under Article 5 may be extended"` currently parse `"5 may"` as a yearless date and can emit an extra-date warning beside a linked deadline record (no false block). Require a capital `May` for yearless dates or skip numbers preceded by `Article`, `Section`, or `Art.`.
- **Additional deadline verbs:** when a wrong date also matches an event date in `case.toml`, these phrasings currently pass or warn instead of blocking:
  - Spanish: `finalizó`, `terminó`, `acaba`, `expira`, `expiró`, `vencerá`
  - English: `passed on`, `would be`
  - French: `est le`
  Add them to `_STRONG_DEADLINE_AFTER` with regression tests.
- **Unusual year phrasing and invalid calendar dates:** `"7 September of 2025"` and `"7 de septiembre del año 2025"` are currently read without the year; an impossible yearless date such as `"29 February"` in a non-leap year is skipped rather than flagged.
- **Safe-failing false blocks on edge sentences:** `"The deadline expired before 10 September 2026"`, `"You met the deadline because your notice was 1 September 2026"`, and `"The first day of the withdrawal period is 25 August 2026"` currently block beside a linked deadline record and need rewording.

## Second-reader validator (`fazan/review.py`)

- **Supported table cells with notes:** `| R1 | … | supported (Art. 9) |` and a supported row whose note column starts with `"no source problem"` can false-block.
- **Additional summary formats:** `**Summary**: …`, `### Summary:`, and `Summary — …` can false-block when `Part 3` says `None identified.`.
- **Unnumbered synonym cells:** table cells using `"not supported"` or `"incorrect"` without an `[Rn]` ID are ignored if the summary line claims zero problems.

## Maintenance and live checks

- **EU acts under a BOE number:** `DOUE-L-…` numbers are recognised as Spanish law. Their EU number (CELEX) is the one to use.
- **Marks of a new source:** `passages.heading()` blocks an unknown mark in the brackets, but not one written into the name of the provision. Look at this when a country is added.
- **Law finder (`fazan sources find COUNTRY --law`):** it reads the commit messages of the legalize project, so a change of their format breaks it. Finland, Estonia and Poland were left out because main acts were missing there on 25 December 2026.
- **Trademark registers (`fazan law trademark`):** `--office euipo`, `oepm`, `uspto`, and `inpi` have not been run against live offices with real credentials yet. Compare the first live result from each office against that office's web page.
- **GitHub polish:** verify the clickable SVG links in `README.md` (`dates.svg`, `quote.svg`) on GitHub and upload `assets/social.png` as the repository social preview image in GitHub settings.
