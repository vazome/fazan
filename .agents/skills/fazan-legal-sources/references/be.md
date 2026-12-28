# Belgian law (Justel)

Federal acts, and the decrees and ordinances of the regions and communities, in French and Dutch. Both languages are equally valid.

```bash
fazan search --in be bail habitation              # words of the title in French, else in Dutch
fazan compare be/1804032154 1649quater
fazan law be text be/2013A11134 --article VI.47 --as-of 20200101 --lang nl
```

- **The number** is `be/` and the numac of the act: `be/2013A11134`. The number of its file works with its signs only: `be/2013-02-28/19`. Without them it looks like a numac. An address `.../eli/loi/.../justel` works too.
- **A code can have two numbers:** the law that enacted it (`2022032058`) and the code itself, with a letter (`2022A32058`). Compare the one with the letter. The transitional rules stand in the other, and the comparison prints them.
- **A provision** is `VI.47`, `1385bis`, `5.1`, `"annexe 1"`. A paragraph gives the whole article.
- **Regions:** the old Civil Code has texts for one region under one number. Without a region you get them all, and an open point. Name yours: `"1716 Région wallonne"`.
- **The old Civil Code** is split into files by articles, such as `be/1804032154` for 1582 to 2010. The new one is a file for each book. `fazan search --in be code civil` finds both.
- **Languages:** `fazan compare` reads the French text. For Dutch: `fazan law be applicable NUMBER --article A --event NAME=DAY --lang nl`.

## How a date is found

Under each article Justel notes who changed it, from which day, and as which change of the act. The version before that change is kept. For a day in the past the tool opens the version before the first change that had not begun. It reads two to five large pages for one article, two seconds apart.

## What stops you, and why

- **"Justel keeps no version from before this change":** the older versions begin around 1995, for some acts later. The words of that day are then not known, which is not the same as unchanged. Look at the official journal.
- **"had begun by the day and is not in these words":** an older version is the page as it stood when the next change came in, and a change can be missing in it. The comparison is `incomplete` then. For a whole act this marks many articles: fetch the one you need alone.
- **"Justel lists it as a change, and no note under the words tells it":** often a law that is published and begins later, but also one that has begun and is not worked in yet. Open the act named there and read when it begins, also in parts. Neither `text` nor `fazan compare` can be quoted as the law of that day then: the comparison is `incomplete`. In the big codes this concerns about one article in twenty-five. An act that Justel shows to begin after your last date is only a note.
- **"a court annulled or limited a part of these words":** the words annulled are still printed. Read the ruling before you quote the article.
- **"future law":** Justel prints some coming wordings beside the ones in force. They are never shown as the law of the day.
- **Transitional rules** come from the acts that changed the article, up to four, newest first, and for a young act from its own final articles. A rule in any other act is not found.

## What it does not cover

- **The authentic text** is the Moniteur belge. Justel says that its texts are for information.
- Judgments, except those you name, see below. Say in the answer that rulings were not searched, if they were not.
- Pictures and some tables: the text says `[IMAGE: see the page]`.
- German translations. They are left at the end of a search and are not compared.
- A search reads the newest and the oldest page of a long list. Add words of the title when the law is missing.

## Courts

```bash
fazan law courts text be ECLI:BE:CASS:2020:ARR.20200109.1N.1       # add FR, NL or DE for that language
fazan law courts text be "1/2024"                                   # Constitutional Court, by number
```

- **No search by words.** Juportal asks for a confirmation that you are no robot before it searches. Ask the user to search at `https://juportal.be/zoekmachine/zoekformulier` and to give you the ECLI. A role number such as `C.19.0139.N` needs that search too.
- **Whose words:** Cassation prints the grounds of the party, with the judgment below, before its own decision, and sometimes the whole request after it. The Constitutional Court writes the views of the parties under A and its own under B. Headings added by Fazan mark this, and `check` warns. Other courts are not marked: read whose words you quote.
- **Translations:** "this is a translation" means that the original is in another language. Quote the original.
- **`CONC`** in the ECLI is the advice of the advocate general. It is not the decision.
- **More recent decision:** Juportal sometimes names one, and the tool says so. When it names none, that shows nothing.
- Decisions of about 2000 to 2015 can have hyphens inside words (`ar-rest`) from their print. Quote them as they stand.
- Each court chooses what it publishes: "has no decision" does not show that there is none.
