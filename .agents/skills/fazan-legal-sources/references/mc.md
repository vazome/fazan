# Law of Monaco (Legimonaco)

Codes, the constitution, laws, ordinances and ministerial orders in French, each as it stood on a day, from the site of the Prince's Government.

```bash
fazan search --in mc "contrat de travail"      # words of the title, or the number of an act
fazan compare mc/loi/1963/03-16-729 4
fazan law mc text mc/code/code-civil --article 198 --as-of 20060101
```

- **The number** is the end of the address on `legimonaco.mc`: `mc/code/code-civil`, `mc/loi/1963/03-16-729` (kind, year, month-day-number), `mc/constitution`. The whole address works too.
- **An article** is `4`, `"art. 1er"`, `"4 bis"` or `200-11`. The tool shows the whole article.
- **The text is consolidated and for information.** Only the printed Journal de Monaco counts.

## What a comparison proves

- **Versions are kept from about 2006.** For an act made since 2006 the first version is its start. For an older act the days before its first version are `CHECK`, and the comparison is `NOT KNOWN`: look in the Journal de Monaco of the time.
- **`in force since`** comes from the list of versions of the article itself. `text of the act since` is only the version of the act: the words can be older.
- **An act that starts in stages.** The site shows all its articles from the first day, also those that start months later. When the act says so, the tool blocks until the last of these days. Read the final article.
- **The site follows the Journal de Monaco**, which comes out on Fridays, and says up to which issue. When that is some days ago the tool tells it as an open point; after three weeks it blocks.
- **A version that starts in the future** is told as an open point for the article.
- **A repealed act** has no words from the day of its repeal. The tool prints what the site says of the repeal.

## Rules on older cases

The note under an article names the acts that wrote it. The tool opens those of the last years: on the site a changing law shows only its own rules, such as "s'appliquent aux contrats conclus postérieurement". A changing act that shows none is told as an open point.

## What it does not cover

- **Judgments.** The site has them: open them there, or say that they were not searched.
- **Treaties and collective agreements**, and the preparatory papers of a law.
- **Pictures** in the annexes: `[IMAGE: see the page]`.
