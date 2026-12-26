# Latvian law (Likumi.lv)

Laws, government regulations (`Ministru kabineta noteikumi`), the constitution (`Satversme`) and other acts, in Latvian. The site belongs to the official publisher, Latvijas Vēstnesis.

```bash
fazan search --in lv darba likums                  # Latvian words of the title, in any order
fazan compare lv/26019 155 "14^1" "pn 25"
fazan law lv text lv/26019 --article 155 --as-of 20210510
```

- **The number** is the one in the address: `likumi.lv/ta/id/26019-darba-likums` is `lv/26019`. The address works too. All versions of an act share it. A date in the address does not count: give `--as-of`.
- **A provision** is `155`, `"14^1"` or `"14.¹"` for a raised number, `"pn 25"` for a transitional provision (`Pārejas noteikumi`), `"1. pielikums"` for an annex. A paragraph (`daļa`) gives the whole provision. In a law `14.1` is read as 14.¹, in a regulation as a part of point 14.
- **These texts are informative.** Where they differ, the published act counts. Say so where a word decides the case.
- **The Civil Code** is one act for each part: `lv/90224` introduction (1 to 25), `lv/90223` family (26 to 381), `lv/90222` inheritance (382 to 840), `lv/90221` property (841 to 1400), `lv/90220` obligations (from 1401), `lv/90219` annexes. `lv/225418` holds all of it, without marks for the articles, and is refused.

## What stops you, and why

- **`NOT YET IN FORCE` with words under it:** the act is in force and prints this provision, but a note under it gives a later start.
- **"a part begins on ...":** the same for a part of the provision. Read the note.
- **"does not hold this change yet", "NOT IN THIS TEXT":** an act in force that the site has not worked in. Read that act.
- **"the Constitutional Court annulled or limited a part":** the site still prints the words, with a note. Open the judgment.
- **"has no text this old":** some old acts have versions only from a later year. On the site itself such a day shows the nearest version, without a warning.
- **"the number ... was struck out and used again":** the same number now holds another rule. Compare the wording before you call it a change.
- **"printed as it was published":** acts that only change others. `text` gives all of it.

## Rules

- They come from the transitional provisions of the act that name yours, or that came with the change, from the start clause of the amending acts, and from the act that ended it.
- The other transitional provisions are listed by number under `Note`. Look at them when none printed decides.
- Judgments that changed the words are named and not read.
- The rules on the return of the Civil Code in 1992 and 1993 stand in laws of their own: `fazan search --in lv civillikuma spēkā stāšanās`.

## What it does not cover

- **Judgments.** Say in the answer that courts were not searched, if they were not.
- **Pictures and attached files**, such as road signs: the tool marks the place and does not read them.
- **The English translations** on the site: not the law, and often older than the text.
