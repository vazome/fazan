# Austrian federal law (RIS)

Acts, constitutional laws and regulations of the Bund, from the legal information system of the Federal Chancellery.

```bash
fazan search --in at Mietrechtsgesetz             # or its abbreviation: MRG
fazan compare at/10002531 16 "Art. 3 § 2"
fazan law at text at/10002531 --article 16 --as-of 20230701
```

- **The number** is the Gesetzesnummer with `at/` in front. The address of an act (`ris.bka.gv.at/GeltendeFassung.wxe?...Gesetzesnummer=...`) works too, but a date or a paragraph in it does not count.
- **A provision** is `16`, `16a`, `"Art. 7"`, `"Art. 3 § 2"` or `"Anlage 1"`. In a law of articles, such as the B-VG, `7` is enough. An Absatz gives the whole provision.
- **Articles of amending acts** stand under the law they change, with their gazette: `"Art. 9, BGBl. I Nr. 50/2013"`. When two have the same number, the tool lists them.
- **Pace:** RIS allows one request every two seconds, so a comparison can take half a minute.

## What stops you, and why

- **`RIS has no wording this old`:** RIS took up older laws as they stood on one day, often around 1990, and does not hold every wording before it. The provision may well have been in force. Look in the gazette of the time.
- **"RIS shows no rule that names that act":** an act changed the provision, and no transitional rule of it was found under the law. Open the act at the address given and read its last provisions.
- **"has not worked this act into the law yet":** a gazette of the last year changes the law, and RIS does not list it yet. Open it and see whether it is about your provision. Older gazettes are not searched.
- **`RIS has 2 texts for this date`:** two wordings overlap. The tool does not choose.
- **`NOT IN FORCE on this date`:** the last wording had ended. A wording that a later act stopped before its first day is left out: it was never in force.
- **Attached files and pictures:** some annexes are only a PDF, and road signs are images. The text says where one is missing.

## Rules and notes

- The rules come from the editors' references (`ÜR`, `Beachte`), from the articles of amending acts under the law, and from its final provisions that name yours. Of a long one, such as § 1503 ABGB, only the paragraphs that name it are printed; the note under them gives the address of the whole.
- Lines marked `RIS note, not law` are written by the editors. They can hold the amounts of today, when the law still prints older ones.
- The consolidated text is informative. Only the gazette (BGBl.) is authentic.

## What it does not cover

- **State law** (Landesrecht), such as building, nature protection or youth protection: RIS has it under "Landesrecht". Save the page with `fazan sources get`; its dates are then not checked.
- **Court decisions**, also those of the VfGH that annul a provision: RIS ends the wording on the day, but the reasons are not fetched. Say in the answer that decisions were not searched.
- The head of a law (its preamble and list of contents).
