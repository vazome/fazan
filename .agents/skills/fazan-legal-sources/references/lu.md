# Luxembourg law (Legilux)

Codes, laws and grand-ducal regulations, in French.

```bash
fazan search --in lu code du travail              # French words of the title, with their accents
fazan compare lu/loi/2006/09/21/n1 5
fazan law lu text lu/code/travail --article "L. 121-6" --as-of 20240101
```

- **The number** is `lu/` and the end of the address on legilux.public.lu: `lu/loi/2006/09/21/n1`, `lu/rgd/1998/08/03/n4`. The addresses of legilux.public.lu and data.legilux.public.lu work too.
- **A code** goes by its name: `lu/code/travail`, `lu/code/civil`, `lu/code/penal`, `lu/code/consommation`. The number of the law that brought it in leads to the same text.
- **A provision** is `5`, `2bis`, `"L. 121-6"`, `1762-5` or `"Annexe 1"`. A paragraph gives the whole article.

## What stops you, and why

- **"no consolidated text of this act":** only about 1,400 acts have one. For every other act Legilux holds the words as first published, and nobody says whether they still hold. Fazan prints them with a CHECK mark and blocks quotations. Read the acts it lists, which changed the law later.
- **"its first one is of":** consolidated texts often begin years after the act. Read the first wording and the acts up to that day by eye.
- **"cannot be read by this program":** the text of that day is a PDF. The Code du travail can be read from November 2020, the Code de la consommation from July 2018, the Code civil and the Code pénal from 2016. The collections `lu/code/route`, `lu/code/sante` and `lu/code/environnement` are PDF only.
- **"none follows it for this day":** there is a hole between two texts. The older one is not taken for that day.
- **"does not hold the changes by":** the register names an act already in force that this text does not contain yet. Read that act.
- **"does not say which act changed them":** the words differ, and no note names the act. Look through the acts listed.
- **`text of the act since`** is the start of the version of the whole act. Legilux also dates each article, but those days are often wrong, so they are not shown.
- **Transitional rules** come from the act itself, when the changing act put them there, and from the changing acts. An act in PDF only is an open point with its address.
- **`«` and `»`** stand around changed words in older texts. They are not counted as a change, but a quotation has to copy them.

## What it does not cover

- **The authentic text** is the act in the Journal officiel (Mémorial). Quote it from there when a word decides.
- Judgments, collective agreements and most communal regulations. Say in the answer that rulings were not searched, if they were not.
- Words struck out in a consolidated text are left out. The official page still shows them, crossed out.
