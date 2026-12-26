# Older US cases, state and federal, by reporter citation

**No official source.** The [Caselaw Access Project](https://case.law) of the Harvard Law School Library scanned the printed reports, and a program read the scans. `fazan check` therefore does not accept its text for a judgment: use it to read and understand a case, then quote the official reporter.

```bash
fazan law us-cases text "69 Cal. 2d 108"                  # volume, reporter, first page
fazan law us-cases text "69 Cal. 2d 108, 443 P.2d 561"    # several citations of one case: the first that is there is read
fazan law us-cases text p2d/443/0131-02                   # one of several cases on a page, by the id from the list
```

- **No search** by words, names or docket numbers. A person can search at https://www.courtlistener.com/ or https://scholar.google.com/ and bring the citation.
- **Reporters:** the archive's own list of about 400 (https://static.case.law/). Spaces and full stops do not matter: `N. Y.`, `N.Y.`.
- **Not here:** the United States Reports ("410 U.S. 113"), which have an official source; anything after about 2017 to 2020, and for many reporters after an earlier year; F.4th.

## What stops you, and why

- **`fazan check` says "not from an official source":** that is right and has no way around. Find the page in the official reporter (a law library, or the court) and quote from there. Without it, tell the user what the scan says in your own words, that it is a scan, and that nobody compared it.
- **"no volume", "no case that begins on page ...":** the archive has gaps. It is **never** proof that a case does not exist or that a citation is invented. Many state cases are there only under the reports of their own state: try the other citation.
- **Several cases listed:** short decisions share a page. Choose by name, court and docket number, never by position.
- **"The page lies inside the case that begins on page ...":** you gave a page of a passage. Cite the first page.
- **"the archive does not say that ... is this case":** it rarely lists the parallel citations. Compare name, court and date with where you read the citation.

## Reading the text

- **Later history is not known.** The archive names the cases that a case cites, never those that came after it. Every answer has to say that nobody looked whether the case was overruled, reversed or vacated, unless the user checked it with a citator.
- **Mistakes of the scan** are single letters, broken words and full stops inside words. The archive's measure (`reading_measure`, best 1) does not find them all: a case rated 1.0 begins with "Negligonce".
- **Whose words:** `## Opinion of the court`, `## Concurrence`, `## Dissent` and the judge's name stand above each part. The archive made these marks, and a separate opinion can be missing or stand unmarked under that of the court. `check` warns when an answer gives a dissent or a concurrence as the court's words. It does not see where the court only repeats what a party argued.
- **Headnotes, syllabus, summary and counsel** are by the reporter. They stand at the end in lines `> [Caselaw Access Project note, not law]` and are never the decision.
- **Pages:** the numbers printed into the text are taken out, and the last notes say with which words each page of the book begins. Use them to find the place in the official reporter.
- **Date:** compared with the head of the case. When the day is not printed there, `decision_date` is empty.
