# Slovak law (Slov-Lex)

Acts, decrees (`vyhláška`) and government orders (`nariadenie vlády`), in Slovak. Czechoslovak acts from 1945 on are there too.

```bash
fazan search --in sk zákonník práce               # Slovak words of the title, accents may be left out, or a number: 311/2001
fazan compare sk/2001/311 13 "príloha 1"
fazan law sk text "311/2001 Z. z." --article "§ 13" --as-of 20200115
```

- **The number** is the year, then the number: 311/2001 Z. z. is `sk/2001/311`. The form people cite works too, `"311/2001 Z. z."` or before 1993 `"40/1964 Zb."`. The Czech form of the same number, `"40/1964 Sb."`, is the act as Czechia has it. An address on `slov-lex.sk` works, and a date in it counts.
- **A provision** is `13`, `"§ 13"`, `13a`, `"čl. 12"` or `"príloha 1"`. A paragraph (`ods.`) gives the whole section. The Constitution has articles (`čl.`) only.
- **These texts are informative.** Only the PDF of the version binds. Say so where a word decides the case.
- **Footnotes** and their marks are left out: they explain and are not law.

## What stops you, and why

- **"the Constitutional Court decided on a request":** Slov-Lex lists a ruling as a change only when the text changed. A suspension (`pozastavenie účinnosti`) or a refused request is found by its title, and the text goes on as if nothing had happened. Open the ruling, see whether it touches your provision, and say so.
- **"NOT IN THIS TEXT":** a new act names this one in its title, is in force, and is not in the table of versions. Open it.
- **"a file of its own", "an image":** the annex is a PDF, as for road signs. The tool cannot compare it: open both versions.
- **"the act has no such provision in the version of this date":** Slov-Lex leaves a provision out until it starts, and after it was repealed. Look at another date.
- **`NOT YET IN FORCE`** with words under it: the act as published, before its first day.
- **"the search of Slov-Lex did not answer":** the texts were read, but nobody looked for rulings. Try again.

## Rules

- Slovak acts put the transitional provisions of a change into the changed act itself, at its end (`Prechodné ustanovenia k úpravám účinným od ...`). The tool prints those of the days on which your provision changed, and those that name it.
- Slov-Lex names the acts that changed an act on a day, not which provision each one changed. The tool finds the day by reading versions between your dates. When there are too many, it tells the stretch in which the change lies.
- For a repealed act the rules come from the act that repealed it.

## What it does not cover

- **Search:** it goes through the titles of the best hundred acts that the portal gives. When a law is missing, add words of the title or give its number. "None" does not say that there is no such law.
- **Judgments,** except those rulings of the Constitutional Court whose title names the act by its number.
- **Orders of towns and regions,** and measures (`opatrenia`) that were only announced in the collection.
