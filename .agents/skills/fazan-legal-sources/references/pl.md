# Polish law (Dziennik Ustaw)

Acts of parliament, in Polish, from the API of the Sejm.

```bash
fazan search --in pl kodeks pracy                      # words of the title, as they stand in it
fazan compare pl/1974/141 25
fazan law pl text pl/1974/141 --article "18(3a)" --as-of 20250101
```

- **The number** is the year and the position in Dziennik Ustaw under which the act was **first** printed: `pl/1974/141`. "Dz.U. 1974 nr 24 poz. 141" and addresses on `isap.sejm.gov.pl` work too. The number of a consolidated text is refused, with the number to use.
- **A raised number is another article.** Write art. 22¹ as `"22(1)"`, never as `221`. The saved text has `22[1]`. A paragraph (§, ust.) gives the whole article.

## How a day is answered

The gazette prints a consolidated text (tekst jednolity) of an act every year or so. Its footnotes name each change since the text before it and the day it started. The tool reads the two texts around your date and these notes, and quotes the final provisions that the announcement repeats.

- **"text of the act since …"** means: these words are proven from that day on. They can be older.
- **"these acts changed … and no text tells which articles":** the act was changed after its last consolidated text. Every article is `NOT KNOWN` from that day, also one that the change left alone. Open the named acts and see whether they touch your article.
- **"changed more than once between":** the words between two changes stand in no consolidated text. Read the first changing act.
- **"cannot be told apart":** words inside a paragraph end or start on another day. Open the PDF at that footnote.
- **"may have been put off":** a text announced a start, and the API has another day for that act. Between the two days the answer is `NOT KNOWN`.
- **"no later text repeats that day":** the start was announced and nothing here contradicts it. See whether another act moved it.
- **"starts on another day than the act":** the last article of an act, or of an act that changed it, can give one article or paragraph a later or an earlier day. Between the days the answer is `NOT KNOWN`. Read that last article.
- **Judgments of the Constitutional Tribunal** can limit an article while its words stay. The tool names them. Read them. One printed after the last consolidated text blocks the articles, because no text has taken it in yet.

## What it does not cover

- **Days before the first consolidated text since 2012**, unless the act itself was printed since then: older texts are scans or have two columns.
- **Regulations (rozporządzenia)**, local law, and annexes and tables of an act.
- **Judgments of courts.** Say in the answer that they were not searched.
- The saved text keeps the misprints of the gazette. The PDF counts.
