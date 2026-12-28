# Law of Georgia, the country (Matsne)

Laws (კანონი), organic laws and codes, in Georgian. The English and Russian pages are translations, not the law. Nothing here is of the US state of Georgia.

```bash
fazan search --in ge შრომის კოდექსი                  # Georgian words of the title
fazan compare ge/1155567 24
fazan law ge text ge/1155567 --article 24 --as-of 20210131
```

- **The number** is the one in the address of the law on `matsne.gov.ge`, with `ge/` in front. The address works too. All versions of a law share it.
- **An article** is `24`, or `24-1` for მუხლი 24¹.
- **It is slow:** the site asks for ten seconds between two requests, and one comparison can need five to ten of them.

## Dates

- The site files a version under the day its change was **signed**. The start is read on the page of the act that made the change (ძალაში შესვლის თარიღი), and in its closing article.
- Words that wait are yellow on the site, with their first day. The tool takes them out and tells you about them. When the day has come, the site takes the colour out of the version it has, without a new one: read by eye, that version shows the new words for the time before too.
- Changes published more than five years before your date are taken as started. The comparison notes it.

## What stops you, and why

- **"started between ... and ...":** the changing act starts in steps. Read its closing article.
- **"the closing article ... gives this article a time of its own":** the law itself starts, pauses or ends this article on another day, or together with another law. Read the closing article and look for that day.
- **"no version has the words of this day":** one change had started and an older one had not.
- **`CHECK: a court limited this article`:** the Constitutional Court struck out a part or a reading of it. The words are printed, but not as the law. Read the ruling.
- **"the site refused the request, or has no document with this number":** it gives one answer for both. Open the address in a browser.

## Rules

They come from the closing articles of the acts that changed the article, and from the law's own (კანონის ამოქმედება, გარდამავალი დებულებები). `გამოქვეყნებისთანავე` means on publication.

## What it does not cover

- **By-laws** as amended: the site sells those texts.
- **Judgments.** Say in the answer that case-law was not searched.
- **Tables that are pictures** and annexes that are files.
