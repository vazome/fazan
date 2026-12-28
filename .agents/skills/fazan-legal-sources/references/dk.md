# Law of Denmark (Retsinformation)

Laws (lov) and their editions (lovbekendtgørelse, LBK), in Danish. No translation there is the law.

```bash
fazan search --in dk funktionærloven                 # the name people use works too
fazan compare dk/2017/1002 "2 a"
fazan law dk text dk/2017/1002 --article "2 a" --as-of 20160601
```

- **The number** is the year and the number in Lovtidende A: LBK nr 1002 of 2017 is `dk/2017/1002`. Any edition of a law leads to all of them, and the saved file then names the first one on the list of the site.
- **A section** is `11`, `2 a` or `"§ 2 a"`. An annex is `"bilag 1"`.
- **It is slow:** a comparison opens five to thirty documents, one in two seconds.

## Dates

Denmark has no text for every day. Now and then a law is printed again with its changes: that is an edition. The acts that change it in between stand apart. The tool reads which sections each act changes and when it starts, and takes the words from

- the edition before your date, when no change of this section had started since;
- the edition after it, when all changes of this section had started by your date and that edition holds them.

For any other date the words stand in no official text. The result is then "not known", with the act that changed the section. "Text of the act since" gives the day from which the tool can prove the words. They can be older.

When a subject moves to another minister, the next edition writes the new title and no act says so. Two wordings can differ in that alone.

## What stops you, and why

- **"No edition has its words yet":** the rules at the end of the file print the change as the act words it ("I § 11, stk. 1, ændres ... til ..."). Read it with the old text. Quote the act that changed the section, and say that no official text joins the two.
- **"The next edition holds a later change too":** the section changed twice between two editions. The words of your date lie between them.
- **"has no text ... that a program can read":** editions from before about 2009. Open the address in a browser.
- **"the act names no day for its start":** a minister decides on it (`fastsætter tidspunktet`). Look for the order that sets the day.
- **"ends on":** an act can end by itself, or a part of it can ("Loven ophæves den ..."), and the site goes on printing the words and can call the act valid. A later act may have moved that day: read the last sections and look for one.
- **"the law is over":** the day on which the site calls a law historic can lie before or after its real end. Find the act that repealed it.
- **"a note of ... speaks of the start of these words":** an edition also prints words that have not started, with a note under the section. Read the note.
- **"changed that act later":** the act that changes the section was itself changed before or after its start. Read both.
- **"Udelades":** the edition leaves the section out, often the one on the start of the law. It stands in the law as it was made.

## Rules

They come from the last sections of the acts that changed the section: when it starts (`træder i kraft`) and for which cases (`finder anvendelse på`, `finder ikke anvendelse på`). One act can change many laws, so read which rule is about yours.

## What it does not cover

- **Orders of ministers** (bekendtgørelser), and the orders that set the start of a law.
- **The Faroe Islands and Greenland:** many laws hold there with other words or not at all, by an order of their own.
- **Judgments** and the papers of the parliament.
