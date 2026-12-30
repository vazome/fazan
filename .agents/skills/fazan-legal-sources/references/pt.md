# Portuguese law (Diário da República)

Acts for which the official gazette keeps a consolidated text: the big codes, the Constitution, and many other laws, decree-laws and regulations. Most acts have none.

```bash
fazan search --in pt "Código do Trabalho"         # or its abbreviation: NRAU
fazan compare pt/lei/7/2009 366 "Anexo Artigo 10"
fazan law pt text pt/lei/7/2009 --article 366 --as-of 20230410
```

- **The number** is `pt/`, the kind, the number and the year: `pt/lei/7/2009`, `pt/lei/7-A/2016`, `pt/decreto-lei/47344/1966`. This works for `lei`, `lei-organica`, `decreto-lei`, `decreto-regulamentar`, `decreto` and `portaria`. Other kinds, such as the Constitution and regional decrees, go by the key in the address of their page: `pt/decreto-aprovacao-constituicao/1976-34520775`. The search gives it, and the address of the page works too, as does one on data.dre.pt.
- **A provision** is `366`, `10-A` or `"Anexo I"`. Many codes are the annex of a law that has articles of its own. When a number appears in both, the tool lists them: `"Anexo Artigo 10"` or `"Diploma Artigo 10"`. A paragraph (n.º) gives the whole article.
- **Pace:** one request a second. A first comparison takes about 20 seconds.

## What stops you, and why

- **"has no consolidated text":** the act may well exist and be in force. The site has it only as it was published. Open it there; Fazan does not compare it. Some codes, such as the one on income tax, have a page that is not open to the public.
- **The page of the site shows other words than the tool:** the site shows a change from the day of the gazette on, also when it starts weeks later. The tool goes by the day it starts.
- **"the site gives no day on which these words start":** read the note under the words and the last articles of the changing act.
- **"is not worked into these words":** the editors list an act or a ruling of the Constitutional Court that concerns the article, and the text does not hold it. The comparison is `incomplete`. Read it. The number can also be the one of an article of the other act.
- **"the site records 'Suspende'":** a suspension without an end. Find out whether it still runs.
- **`text of the act since`** is the day of publication: the site does not say when the act started.
- **"could not answer", "may have changed" (exit 4):** the site has no documented interface. This says nothing about the law.

## Rules and notes

- The rules come from the acts that changed the article or repealed the law (articles on `aplicação no tempo`, transition and entry into force), and from the law itself when it is young or names the article. Corrections (`Retificação`) are not opened.
- "the editors write on the start of this act" can name articles that started later than the rest.
- Lines marked `Diário da República note, not law` are written by the editors.
- The consolidated text has no legal value. When a word decides, quote the act in the gazette.

## Constitutional Court

```bash
fazan law const-courts search pt 'renda "direito à habitação"' --from 20200101 --to 20201231
fazan law const-courts text pt 268/2023
```

- **Search:** all the words have to be in the ruling, and other forms of a word count too. Accents matter. It shows 10 at most, in the order of the site. The site stops counting at 1000 and then leaves rulings out: the command says so. Use a phrase, or shorter periods. The list gives the year of a ruling, and `text` its day.
- "Has no decision for this search" does not show that there is none: try other words, and say what you searched for.
- Rulings (`acórdãos`) by number and year. Fazan saves one only when its number, court and day can be read in the text.
- Votes of single judges stand under "Separate opinion". Never quote them as the ruling. What the parties said is not marked: read around the words you quote.
- The site says that the official version is the one in the archives of the court.
- The decisions of a single judge (`decisões sumárias`) are not read. The search is for rulings only.

## What it does not cover

- Acts without a consolidated text, collective agreements, and judgments of the other courts (dgsi.pt). Say in the answer that rulings were not searched.
- Provisions that got a new number: the tool follows the number, not the words.
