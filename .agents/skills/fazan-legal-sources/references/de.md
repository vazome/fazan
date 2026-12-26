# Germany: decisions of the federal courts

From the portal of the federal government, testphase.rechtsinformationen.bund.de, without a key. It is a **trial service**: it says that "the dataset is not yet complete". A decision that is not there can exist: say so in the answer.

```bash
fazan law de-courts search '"Erfüllungsort der Nacherfüllung"' --court BGH --from 20110101 --to 20151231
fazan law de-courts search --file-number "2 BvR 780/16"
fazan law de-courts text "VIII ZR 220/10"        # or an ECLI, a document number (KORE303362011), or the address
```

- **Courts:** `BVerfG` (constitution), `BGH` (civil and criminal), `BVerwG` (administrative), `BFH` (tax), `BAG` (labour), `BSG` (social security), `BPatG` (patents and trademarks). Decisions start in 2010.
- **Words** in German. All must be there, in any order and form; a phrase goes in quotes. `about` in the results is a line by the editors.
- **File number** (Aktenzeichen): keep its spaces. Several decisions can share one, such as an order and the judgment after it: the command lists them, choose by the date and ask with the `id`. The Federal Administrative Court writes `7 A 2.15`, the portal `7 A 2/15`: both work.
- **ECLI:** older decisions have none there. Ask with the file number.

## What you may quote as the court

- **Tenor** is the order, **Entscheidungsgründe** or **Gründe** the reasons. Quote these, with the paragraph number `[12]` (Rn. 12).
- **Leitsatz** (headnote) is written or approved by the judges, but is not the reasoning. It is saved as notes and `check` does not accept it as a quotation: find the paragraph that says it.
- **Tatbestand** gives the facts and what the parties said. An order (Beschluss) often has no such part: its facts stand in section A or I of the Gründe, without a heading.
- **Inside the reasons** the court first tells what the court below or a party said ("Das Berufungsgericht hat ausgeführt: ... Die Kläger seien ..."). `check` warns when it sees this, but cannot see it always: read the paragraphs before your quotation. The court's own view often starts with "Diese Beurteilung hält rechtlicher Nachprüfung (nicht) stand".
- **Abweichende Meinung** is a dissent. Its paragraphs are numbered from 1 again: say that it is the dissent.
- **Later decisions** in the same case are named when the portal knows them: read them. When none is named, that does not prove that there is none.
- **Missing parts:** some decisions of the Federal Administrative Court come without their Tenor, and images are not in the text. The command says so.

## What it does not cover

- **Courts of the states** (Amtsgericht, Landgericht, Oberlandesgericht and the like), and decisions from before 2010. Say in the answer that they were not searched.
- **Law by date.** The portal has today's wording only, and so has `gesetze-im-internet.de`. A judgment applies the law of its own time: compare the paragraph it names with the law on your dates.
- **Licence:** not settled. The data "is intended to be made available as open data", and the licence is "expected to be determined by 2028".
