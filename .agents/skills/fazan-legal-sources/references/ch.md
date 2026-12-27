# Swiss federal law (Fedlex)

Federal acts, ordinances and treaties, in German, French and Italian. The three languages bind equally.

```bash
fazan search --in ch Obligationenrecht            # words of the title in any of the three languages, or OR, DSG, CO
fazan compare ch/220 329g "Art. 329g bis"
fazan law ch text ch/220 --article 329g --as-of 20240301 --lang fr
```

- **The number** is `ch/` and the number in the Systematic Compilation (SR, RS): `ch/220`, `ch/0.142.112.681` for a treaty. An address on fedlex.admin.ch works too, also of one article.
- **A repealed act** often leaves its number to the next one. The number then means the newer act, and the older one goes by its address: `ch/cc/1993/1945_1945_1945`. The search and the open points give it.
- **A provision** is `329g`, `"Art. 329g bis"`, `"Anhang 1"`, `"Anhang I Art. 5"`, `"SchlT 1"` or `"Übergangsbestimmungen 16. Dezember 2005 Art. 2"`. A paragraph gives the whole article.
- **Languages:** `fazan compare` reads the German text. For another one: `fazan law ch applicable NUMBER --article A --event NAME=DAY --lang fr`.

## What stops you, and why

- **"cannot be read by this program":** the versions from before about 2021 are PDF only, in some acts with a single exception. The comparison is then not known, which is not the same as unchanged. Open the PDF named in the open point and read the article there; notes and small numbers run into its text, so it is not compared for you.
- **`text of the act since`** is the start of the version of the whole act, not of the article. The notes under an article say who changed it and when. They leave out some changes of single words, so a wording is only told for days whose version was read.
- **"Fedlex names no act that changed them":** the words differ and no note or list says why. Look at the difference: it can be a word replaced in the whole act.
- **Transitional rules** come from the end of the act, from the act that changed the article (readable from the middle of 2022) and, for a young act, from its own final articles. A changing act that is PDF only is an open point with its address.
- **For private law** older than the act, the general rule is in the Civil Code: `fazan compare ch/210 "SchlT 1" "SchlT 2" "SchlT 3" "SchlT 4"`.
- **Two acts on one number:** when a date of the case is older than the act, compare the older act as well.

## What it does not cover

- **The binding text** is the PDF in the Official Compilation (AS, RO, RU). Fedlex says so itself: quote it from there when a word decides.
- Cantonal and communal law, and judgments: the Federal Supreme Court is on bger.ch, which a person has to open in a browser, since it blocks programs. Say in the answer that rulings were not searched, if they were not.
- Some old acts, and drafts, have no state on Fedlex. They are not found by title.
- Titles in English and Romansh, and those translations: they do not bind.
