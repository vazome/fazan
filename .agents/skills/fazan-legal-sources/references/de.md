# Germany: federal law and decisions of the federal courts

## Federal law (Gesetze im Internet)

Federal acts and ordinances, in German, with **today's text only**. The law of the states (Länder) is not there: for Nordrhein-Westfalen and Sachsen see [de-laender.md](de-laender.md), for Bayern [de-by.md](de-by.md).

```bash
fazan search --in de Kündigungsschutzgesetz            # words of the title, or the abbreviation
fazan law de text de/bgb --article 573c
fazan compare de/bgb 573c
```

- **The number** is the name of the folder on `gesetze-im-internet.de`, mostly the abbreviation: `de/bgb`, `de/kschg`, `de/muschg_2018`. An address there works too, also of one section: `https://www.gesetze-im-internet.de/bgb/__573c.html`.
- **A provision** is `573c`, `"§ 573c"` or, in an act with articles, `"Art 5"`.
- **Not official:** the ministry says that these consolidated texts are not. The act in the Bundesgesetzblatt counts.

**A comparison is `NOT KNOWN` for most earlier days.** The source names the last act that changed the law as a whole. It does not say which section was changed, nor when. An earlier day is proven only when the source had already made its file of the act by then, or when the last change is more than ten years older. An open point then says so. Never take today's words for an earlier day yourself: find the older words in the Bundesgesetzblatt, or say that you could not.

- **`noch nicht berücksichtigt`:** a change has started and the text does not have it. The tool then shows no words. Read the act it names.
- **`textlich nachgewiesen, dokumentarisch noch nicht abschließend bearbeitet`:** the change is in the text.
- The small numbers of the sentences are left out. Notes such as "Zur Anwendung vgl. § 578" are by the editors: they show where to look.
- The portal `testphase.rechtsinformationen.bund.de` has federal law too. It is not used for it: it is a trial, its licence is not settled, and in two answers tested on 27 December 2026 the period of the text was empty.

## Decisions of the federal courts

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

### What you may quote as the court

- **Tenor** is the order, **Entscheidungsgründe** or **Gründe** the reasons. Quote these, with the paragraph number `[12]` (Rn. 12).
- **Leitsatz** (headnote) is written or approved by the judges, but is not the reasoning. It is saved as notes and `check` does not accept it as a quotation: find the paragraph that says it.
- **Tatbestand** gives the facts and what the parties said. An order (Beschluss) often has no such part: its facts stand in section A or I of the Gründe, without a heading.
- **Inside the reasons** the court first tells what the court below or a party said ("Das Berufungsgericht hat ausgeführt: ... Die Kläger seien ..."). `check` warns when it sees this, but cannot see it always: read the paragraphs before your quotation. The court's own view often starts with "Diese Beurteilung hält rechtlicher Nachprüfung (nicht) stand".
- **Abweichende Meinung** is a dissent. Its paragraphs are numbered from 1 again: say that it is the dissent.
- **Later decisions** in the same case are named when the portal knows them: read them. When none is named, that does not prove that there is none.
- **Missing parts:** some decisions of the Federal Administrative Court come without their Tenor, and images are not in the text. The command says so.

### What the courts part does not cover

- **Courts of the states** (Amtsgericht, Landgericht, Oberlandesgericht and the like), and decisions from before 2010. Say in the answer that they were not searched.
- **Law by date.** The portal has today's wording only. A judgment applies the law of its own time: compare the paragraph it names with the law on your dates.
- **Licence:** not settled. The data "is intended to be made available as open data", and the licence is "expected to be determined by 2028".
