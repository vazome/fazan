# Austrian federal law and court decisions (RIS)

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
- **"has not worked this act into the law yet":** a gazette of the last year changes the law, and RIS does not list it yet. The tool reads its instructions ("§ 408 Abs. 1 lautet:"). When one names your provision, or names none at all, `compare` is `incomplete`: open the gazette and read the change and its start. When none does, or it starts after your last date, a note tells it. Older gazettes are not searched.
- **`RIS has 2 texts for this date`:** two wordings overlap. The tool does not choose.
- **`NOT IN FORCE on this date`:** the last wording had ended. A wording that a later act stopped before its first day is left out: it was never in force.
- **Attached files and pictures:** some annexes are only a PDF, and road signs are images. The text says where one is missing.

## Rules and notes

- The rules come from the editors' references (`ÜR`, `Beachte`), from the articles of amending acts under the law, and from its final provisions that name yours. Of a long one, such as § 1503 ABGB, only the paragraphs that name it are printed; the note under them gives the address of the whole.
- Lines marked `RIS note, not law` are written by the editors. They can hold the amounts of today, when the law still prints older ones.
- The consolidated text is informative. Only the gazette (BGBl.) is authentic.

## What it does not cover

- **State law** (Landesrecht), such as building, nature protection or youth protection: RIS has it under "Landesrecht". Save the page with `fazan sources get`; its dates are then not checked.
- **What courts did to a provision:** RIS ends a wording on the day the VfGH annuls it, but `compare` does not fetch the reasons. Search the decisions yourself (below), or say in the answer that they were not searched.
- The head of a law (its preamble and list of contents).

## Decisions of courts, tribunals and the data protection authority

```bash
fazan law at-courts search "Schneeballsystem" --from 20220101 --to 20221231
fazan law at-courts search "Löschung" --court dsk
fazan law at-courts text "10 Ob 23/21m"                 # or an ECLI:AT:..., or the document number of RIS
```

- **Search** looks in the full text of decisions, the newest first. All words must be there; a phrase in quotes is kept together. Without `--court` it asks the three supreme courts (`justiz`, `vfgh`, `vwgh`). `--help` lists the others.
- **One number, several decisions:** a case can be decided in steps. The tool lists them with their days; ask again with the document number under `fetch`.
- **Several cases decided together:** RIS may list only the first number, with "ua". The others are then not found.
- **Headnotes (Rechtssätze)**, such as RS0128703, are written by editors and rest on many decisions. They are never saved: the tool names the decisions behind them, and you read one. "RIS has only a headnote" means that the text of the decision is not there.
- **`RIS note, not law`** marks what stands around a decision, such as the Leitsatz. Do not quote it as the court's words.
- **`Text (before the court's own assessment)`** in decisions of the civil and criminal courts tells the facts, the claims and what the courts below said. The court's own view stands under "Rechtliche Beurteilung".
- **No judgments:** `dsk` (data protection authority), `dok` (civil servants' discipline), `pvak` and `gbk` are saved as documents. For an order of the data protection authority, look at the note on "Anfechtung": a court may have changed it.
- **The day** is that of the decision. If RIS gives one that cannot be right, the tool leaves it out and says so.
- RIS does not publish every decision, and few of the lower civil and criminal courts.
