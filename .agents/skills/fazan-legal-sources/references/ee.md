# Estonian law (Riigi Teataja)

Laws and national regulations, in Estonian.

```bash
fazan search --in ee töölepingu seadus             # Estonian words as they stand together in the title, or an abbreviation: TLS
fazan compare ee/13198023 29 "139^8"
fazan law ee text ee/13198023 --article 29 --as-of 20220910
```

- **The number:** every version of a law has its own. Any of them, with `ee/` in front, leads to the law, and so does its address `riigiteataja.ee/akt/<number>`. The tool shows the number of the oldest version, which does not change. A date is given with `--as-of`, never by the number.
- **A provision** is `29`, `"139^8"` or `"§ 139⁸"` for a raised number, `"Lisa 1"` for an annex. A paragraph (lõige) gives the whole provision.
- **These texts are the law:** the official gazette publishes them itself. The English translations on the site are not, and are not fetched.

## What stops you, and why

- **"never came into force":** the gazette publishes versions ahead of time, and a later act can replace one before its first day. Such a version looks current on the site: it has a start and no end. Use the number that the tool names.
- **"starts in the future":** the same can still happen to this text.
- **"leaves this provision out of its text"** (`Käesolevast tekstist välja jäetud`): not repealed. Mostly these provisions only changed other laws. Read the act as first published, at the address given.
- **"has no text this old":** the versions begin on 1 June 2002. The law was in force before, with words that are not there.
- **"lists none for ... under this title":** the act ended, or goes on under another title. Open the page and look.
- **`NOT IN FORCE ...: the act was repealed`:** the rules then come from the acts that repealed it.
- **"this text has 2 provisions of this number", "a text without a number speaks of":** read the page. The second is often a correction of the gazette (`Õiend`).

## Rules

- They come from the implementing provisions of the act (`rakendussätted`), from its implementing act where it has one (the law of obligations and the penal code do), and from the acts that the notes name beside your provision.
- A note names only the last act that changed a paragraph. If it was changed twice between your dates, the first act is not shown: compare a date between them too.
- Implementing provisions that do not name yours are listed by title under `Note`. Read the titles: one of them can still be about your case.

## What it does not cover

- **Regulations of towns and parishes:** the search leaves them out. The number of one works.
- **Annexes** in a file, mostly PDF: the tool says that they exist and does not read them.
- **Judgments of the lower courts.** Where the gazette notes a decision of the Supreme Court beside a provision, the tool shows the note. Say in the answer that rulings were not searched, if they were not.

## Supreme Court (Riigikohus)

```bash
fazan law courts search ee 'koer' --from 20150101    # the newest 25 at most
fazan law courts text ee 3-2-1-25-10       # or 2-21-14760/58, or the address of the ruling
```

- **A case can hold several documents.** `5-19-29` lists them; ask with the number behind the slash. In older cases all have one number: ask with that of the file, as the message shows it, `"3-4-1-6-12#206101279"`.
- **An opinion of a judge (`eriarvamus`, `konkureeriv arvamus`) has a number of its own.** Its text stands under "Separate opinion": never quote it as the ruling. Its day comes from the list of the case.
- **Whose words:** under `MENETLUSOSALISTE PÕHJENDUSED` speak the parties, under `ASJAOLUD JA MENETLUSE KÄIK` stand the facts and the courts below. The court's own view is under `KOLLEEGIUMI SEISUKOHT` or `ÜLDKOGU SEISUKOHT`. `check` warns when a quotation stands elsewhere.
- **The search looks for your words in this order, one after the other.** One word, or two that belong together, finds the most. "No decision" does not show that there is none: try other forms of the word.
