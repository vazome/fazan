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
- **Judgments.** Where the gazette notes a decision of the Supreme Court beside a provision, the tool shows the note. Say in the answer that rulings were not searched, if they were not.
