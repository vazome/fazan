# Mexican federal law (Chamber of Deputies)

The federal laws in force, in Spanish, with **today's text only**. The laws of the states are not here.

```bash
fazan search --in mx federal trabajo                   # words of the title
fazan compare mx/lft 76
fazan law mx text mx/ccf --article "1834 Bis"
```

- **The number** is the name of the law's page at the Chamber: `mx/lft` is https://www.diputados.gob.mx/LeyesBiblio/ref/lft.htm. The Constitution is `mx/cpeum`.
- **A provision** is an article: `76`, `"283 Quáter"`, `899-F`. Its paragraphs and fractions stand in its text.
- **Is it official?** Only the Diario Oficial de la Federación (DOF) counts. The Chamber calls its compilation "sólo de carácter informativo".

## What a comparison proves

Under the words the Chamber writes the days on which they were changed: `Artículo reformado DOF 27-12-2022`. **That is the day of publication and often not the day of the start.** The start stands in the transitional articles of the decree, which the PDF has for decrees since 1998. Fazan reads it there: then today's words are proven back to that day. Before it the answer is `NOT KNOWN`.

- **The rule for the start** is what the decree says of itself. Only when it is silent do articles 3 and 4 of the Código Civil Federal set one (three days after publication, later outside the place of the gazette). Fazan does not count that: a start that the decree does not tell blocks for ten years.
- **A change stands in the text as soon as it is published,** also when it starts later. Until its start the answer is `NOT KNOWN`.
- **"A los 180 días de su publicación"** is counted to the day after, so the start can be a day too late.
- **A decree that starts in parts:** the latest of its days is taken. A part is left out only when its sentence names other articles or another law, and an open point quotes it. Read that sentence.
- **A chapter that was added or changed** counts as a change of each article in it.
- **`CHECK: the Supreme Court declared a part of these words invalid`:** the text still prints them. Read the judgment.
- **The list goes up to a day,** which every comparison names. Look in the [DOF](https://www.dof.gob.mx) for later decrees.

## Rules on older cases

The transitional articles of the last changes are printed, those of other decrees that name the article, and those of the law itself. They often leave older proceedings or contracts to the older words.

## What it does not cover

- **Older wordings.** The page of the law links each decree since the first (scans before 1998): it has the words that a decree brought, not the whole article before it.
- **Repealed laws:** https://www.diputados.gob.mx/LeyesBiblio/abroga.htm.
- **Tables:** the PDF is read as lines of text. Compare numbers in a table with the PDF.
- **Regulations, laws of the states and judgments.** Say in the answer that they were not searched.
