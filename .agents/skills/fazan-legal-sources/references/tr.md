# Turkish law (Mevzuat Bilgi Sistemi)

Laws and decree laws (KHK) in force, in Turkish, with **today's text only**, from the site of the Presidency.

```bash
fazan search --in tr "borçlar kanunu"      # words of the title, or the number of the law
fazan compare tr/1.5.4857 41
fazan law tr text tr/1.5.4857 --article "Geçici 8"
```

- **The number** is kind, series (`Tertip`) and number, as the site names its files: `tr/1.5.4857` is the law (1) of the fifth series with the number 4857. Decree laws are kind 4. An address on `mevzuat.gov.tr` works too. The number of a law alone is refused: the numbers began anew with each series.
- **A provision** is `41`, `"m. 41"`, `68/a`, `"Ek 2"`, `"Geçici 8"` or `"Mükerrer 20"`. In `17/2` the 2 is a paragraph, and the tool shows the whole article.
- **The text is consolidated.** The act itself is the one in the Resmî Gazete.

## What a comparison proves

Three things tell when an article changed: the notes in the text, the footnotes, and the table at the end of the act with the day each change started. The tool reads all three. So today's words are proven back to the last change of the article, and `same` can be true back to that day. Before it the answer is `NOT KNOWN`: the older words are not here.

- **An act with several starting days in the table** for one article counts from the last of them.
- **"without a day of its start":** the table does not name the change, or says only "on its publication, valid from an earlier day". It blocks for ten years after the act. Look up the day in the Resmî Gazete.
- **A judgment of the Constitutional Court that starts later** is told as an open point, with its day. The words stay the law until then.
- **The site gives no day for its text.** It says that it works changes in every day, on the day they start. Look for changes of the last days in the Resmî Gazete.
- **Footnotes often hold the words that were replaced.** They are notes of the editors: read them to see what changed, and quote the older words from the act in the Resmî Gazete.

## Rules on older cases

- `Geçici Madde` (temporary articles) are the transitional rules. The tool prints those that came with a change of your article or name it.
- `İşlenemeyen hükümler` are rules of later acts that the editors print behind the law. They are printed too.
- What an amending act says about its own start is not here. Open that act at the Resmî Gazete.

## What it does not cover

- **Repealed laws**, and older wordings.
- **Regulations, presidential decrees and communiqués.** The site has them: open them there.
- **Amounts that rise every year**, such as fines. The law has the first amount: the one of a year is in a communiqué.
- **Judgments.** Say in the answer that they were not searched.
