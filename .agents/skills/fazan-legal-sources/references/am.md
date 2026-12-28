# Law of Armenia (ARLIS)

Laws (օրենք), codes (օրենսգիրք), government decisions and ministers' orders, in Armenian. The English and Russian texts on the site are translations, not the law.

```bash
fazan search --in am աշխատանքային օրենսգիրք         # Armenian words of the title
fazan compare am/51 113
fazan law am text am/51 --article 113 --as-of 20220601
```

- **The number** is the one in the address of the act on `arlis.am`, with `am/` in front. Each version has a number of its own, and all of them lead to the act: a search can give `am/235752`, and the saved file then says `am/51`.
- **An article** is `113`, or `3.1`. For an act without articles, such as a government decision, write `text`.
- **It is slow:** a comparison opens five to fifteen pages, one in two seconds.

## Dates

Each version says from which day to which day it held. The last day of one is the first day of the next, and belongs to the next.

A change can start in steps. The site then writes the later part into the version it already has, on the day that part starts, and takes its note away. So a version of October can show the words of January. The tool compares the article with the version before. Where they differ, it reads the closing article of the acts that changed it.

## What stops you, and why

- **"a part of ... started on ...":** your date lies before that day, in the same version. Read the act named: it says which words came later.
- **"a program cannot read when each part of that act started":** its closing article counts in months, or names no day for an exception.
- **"holds only the note that the act was repealed":** the last version of a repealed act has no words, and the site can put it in place some days before the act is over. Read the version before it.
- **"the Constitutional Court ruled on this article":** the site links the decision. Read it, or say in the answer that you did not.

## Rules

They come from the closing articles (Եզրափակիչ մաս և անցումային դրույթներ) of the acts that changed the article in the three years before your first date, or later. Under the article, a note says which of these acts have transitional rules: `օրենքն ունի անցումային դրույթ`.

## What it does not cover

- **Judgments** of the Court of Cassation and the reasons of the Constitutional Court.
- **Pictures and attached files** in an act.
